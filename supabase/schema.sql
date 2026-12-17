-- Database for player accounts: run once in the Supabase SQL editor (Dashboard > SQL Editor > New query).
-- Sign-up and sign-in use Supabase Auth; these tables hold everything else.
-- The game reaches them only through /api/account, which uses the service role key, so row level security is
-- switched on with no policies: nothing here can be read or written with the public keys.

create table if not exists public.profiles (
    id uuid primary key references auth.users (id) on delete cascade,
    username text not null check (username ~ '^[A-Za-z0-9_]{3,20}$'),
    rating integer not null default 1200,
    rated_games integer not null default 0,
    created_at timestamptz not null default now()
);
-- Premium (unlimited hints, and the mistakes of every game come back as puzzles) until this time; null: never had it.
-- Until payments are set up it is given by hand, e.g.
--     update public.profiles set premium_until = now() + interval '30 days' where lower(username) = 'someone';
alter table public.profiles add column if not exists premium_until timestamptz;
-- usernames are unique regardless of case
create unique index if not exists profiles_username_lower on public.profiles (lower(username));
create index if not exists profiles_rating on public.profiles (rating desc) where rated_games > 0;

-- finished games, saved for the player who played them
create table if not exists public.games (
    id bigint generated always as identity primary key,
    user_id uuid not null references public.profiles (id) on delete cascade,
    mode text not null check (mode in ('ai', 'local', 'online')),
    ai_level integer,
    color text check (color in ('w', 'b')),
    opponent text,
    result text not null check (result in ('1-0', '0-1', '1/2-1/2', '*')),
    pgn text not null,
    played_at timestamptz not null default now()
);
create index if not exists games_user_played on public.games (user_id, played_at desc);

-- results of online games as each player reported them; a rating changes once per game (see api/account.py)
create table if not exists public.online_reports (
    id bigint generated always as identity primary key,
    game_hash text not null,
    reporter uuid not null references public.profiles (id) on delete cascade,
    white_id uuid not null references public.profiles (id) on delete cascade,
    black_id uuid not null references public.profiles (id) on delete cascade,
    result text not null check (result in ('1-0', '0-1', '1/2-1/2')),
    applied boolean not null default false,
    created_at timestamptz not null default now(),
    unique (game_hash, reporter)
);
create index if not exists online_reports_hash on public.online_reports (game_hash);

-- the player's mistakes from analyzed games, kept as puzzles (game/mistakes.py): the position before the opponent's
-- move (fen), that move and the best answer (moves), and the move played in the game instead (played). solved counts
-- the solves in a row (2: learned), due_at is when it comes back, found_at when a game last had it (see api/account.py)
create table if not exists public.mistakes (
    id bigint generated always as identity primary key,
    user_id uuid not null references public.profiles (id) on delete cascade,
    fen text not null,
    moves text not null,
    played text not null,
    score real not null,
    loss real not null,
    opponent text,
    ply integer,
    solved integer not null default 0,
    due_at timestamptz not null default now(),
    found_at timestamptz not null default now(),
    unique (user_id, fen, moves, played)
);
create index if not exists mistakes_user_found on public.mistakes (user_id, found_at desc);

-- every new account gets a profile, with the username passed as sign-up metadata
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
begin
    insert into public.profiles (id, username) values (new.id, new.raw_user_meta_data ->> 'username');
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users
    for each row execute function public.handle_new_user();

create index if not exists online_reports_pair on public.online_reports (white_id, black_id) where applied;

-- applies an online game to both ratings (Elo, K = 32), at most once per game even if both players
-- report at the same moment, and at most 3 rated games per pair of players in 24 hours
-- returns 'applied', 'counted' (the game was already applied) or 'limit' (the pair reached the daily limit)
drop function if exists public.apply_rated_game(text, uuid, uuid, numeric);
create or replace function public.apply_rated_game(p_hash text, p_white uuid, p_black uuid, p_white_score numeric)
returns text
language plpgsql security definer set search_path = public as $$
declare
    white_before integer;
    black_before integer;
    delta integer;
begin
    perform 1 from public.online_reports where game_hash = p_hash for update;
    if exists (select 1 from public.online_reports where game_hash = p_hash and applied) then
        return 'counted';
    end if;
    -- locking both profiles (in a fixed order) also makes concurrent games of this pair count one at a time
    perform 1 from public.profiles where id in (p_white, p_black) order by id for update;
    if (select count(distinct game_hash) from public.online_reports
        where applied and created_at > now() - interval '24 hours'
          and ((white_id = p_white and black_id = p_black) or (white_id = p_black and black_id = p_white))) >= 3 then
        return 'limit';
    end if;
    update public.online_reports set applied = true where game_hash = p_hash;

    select rating into white_before from public.profiles where id = p_white;
    select rating into black_before from public.profiles where id = p_black;
    delta := round(32 * (p_white_score - 1 / (1 + power(10, (black_before - white_before) / 400.0))));
    update public.profiles set rating = rating + delta, rated_games = rated_games + 1 where id = p_white;
    update public.profiles set rating = rating - delta, rated_games = rated_games + 1 where id = p_black;
    return 'applied';
end;
$$;

revoke execute on function public.apply_rated_game(text, uuid, uuid, numeric) from public, anon, authenticated;

-- request counters of api/llm.py's rate limit, shared by every serverless instance (fixed windows)
-- rate_limit_hit counts one request of a bucket and returns 0 when it is within p_limit for the current window of
-- p_window_seconds, else the seconds until the next window; the Python side falls back to a counter in memory
-- while this function isn't there
create table if not exists public.rate_limits (
    bucket text not null,
    window_start bigint not null,
    hits integer not null default 0,
    primary key (bucket, window_start)
);

drop function if exists public.rate_limit_hit(text, integer, integer);
create or replace function public.rate_limit_hit(p_bucket text, p_window_seconds integer, p_limit integer)
returns integer
language plpgsql security definer set search_path = public as $$
declare
    now_s bigint := floor(extract(epoch from now()));
    window_s bigint;
    used integer;
begin
    if p_window_seconds < 1 then
        raise exception 'p_window_seconds must be at least 1';
    end if;
    window_s := (now_s / p_window_seconds) * p_window_seconds;
    insert into public.rate_limits as r (bucket, window_start, hits) values (p_bucket, window_s, 1)
    on conflict (bucket, window_start) do update set hits = r.hits + 1
    returning r.hits into used;
    if random() < 0.01 then  -- now and then forget the windows of past days
        delete from public.rate_limits where window_start < now_s - 86400;
    end if;
    if used > p_limit then
        return greatest(1, (window_s + p_window_seconds - now_s)::integer);
    end if;
    return 0;
end;
$$;

revoke execute on function public.rate_limit_hit(text, integer, integer) from public, anon, authenticated;

alter table public.profiles enable row level security;
alter table public.games enable row level security;
alter table public.online_reports enable row level security;
alter table public.mistakes enable row level security;
alter table public.rate_limits enable row level security;
