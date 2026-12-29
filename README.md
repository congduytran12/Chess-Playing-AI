# Chess

[![tests](https://github.com/congduytran12/Chess-Playing-AI/actions/workflows/tests.yml/badge.svg)](https://github.com/congduytran12/Chess-Playing-AI/actions/workflows/tests.yml) [![lint](https://github.com/congduytran12/Chess-Playing-AI/actions/workflows/lint.yml/badge.svg)](https://github.com/congduytran12/Chess-Playing-AI/actions/workflows/lint.yml)

A chess game written in Python with Pygame. You can play against the computer (Stockfish), against a friend on the same screen, or online with a room code. It runs on the desktop and in the browser (Python compiled to WebAssembly with pygbag).

## Features

### Game modes

Switch modes with the **Mode** dropdown:

- **Local vs AI:** play the computer at five levels (Easy, Normal, Hard, Very Hard, Impossible). You can play as White, Black, or a random color. When you play Black, the board flips and the AI moves first.
- **Local 2-Player:** two players take turns on the same screen.
- **Online Multiplayer:** host a game to get a room code, and your opponent joins with it. The host plays White and sets the time control. When a game is over, **Rematch** starts the next one with the colors swapped; **New game** keeps them.
- **Puzzles:** find the best moves of a position, one after the other; the opponent answers each right move. A wrong move comes back (the first one of a puzzle lowers your puzzle rating), **Hint** first rings the piece to move, and pressed again shows the move (solving with a hint leaves the rating alone) and **Skip** counts as a miss and plays the solution out on the board, and **Next puzzle** goes on. The puzzle's themes (Fork, Pin, Mate in 2...) show once it's over. Puzzles get harder as your puzzle rating rises, and your rating and streak are kept on your device. There are 600 puzzles from 500 to 2400 rating.
- **Your mistakes:** after the analysis of a game, **Practice** turns your own `??` and `?` moves into puzzles: find the move you should have played. The best move, a mate, or another move that loses little all solve it. Signed in, your mistakes are kept in your account and come back for practice; Premium accounts get them spaced out over time, others get the mistakes of the last game analyzed.

### The AI

- **Stockfish:** the computer's moves, the hints and the game analysis come from [Stockfish](https://stockfishchess.org/). In the browser, the computer plays with [stockfish.js](https://github.com/nmrugg/stockfish.js) 19's lite single-threaded build (about 1.8 MB), which runs in the background while you play. Hints and the analysis use a full engine, loaded when you sign in or first press **Hint**: in Chrome, Edge and Firefox (the site is cross-origin isolated, so it can run threads) stockfish.js 19's multi-threaded build, searching on several of your cores at once (up to 8; 4 on a phone), several times as much as the computer on Impossible in the same 5 seconds; in Safari, a newer single-threaded Stockfish. On the desktop the game uses a Stockfish program on your computer (see [Installation](#installation--how-to-play)).
- **Levels:** each level holds Stockfish to a playing strength: about 1320 Elo on Easy, 1600 on Normal, 1900 on Hard and 2300 on Very Hard. Impossible is full strength. Each level also has a time budget, from 0.3 s on Easy to 5 s on Impossible. Hints and the analysis always use full strength.
- **The built-in AI:** when there is no Stockfish (a desktop without it, or a browser that can't load it), the game's own AI plays instead. It thinks for the same time budgets, searching one move deeper at a time, so it never freezes the game. Easy and Normal also add some randomness, so they stay beatable.
- **The built-in AI's search:** NegaMax with alpha-beta pruning. It also:
  - keeps following captures past the normal search depth, so it doesn't misjudge trades
  - follows checking sequences further, so it sees mating attacks
  - remembers positions it has already searched
  - avoids repeating positions when it's winning
- **The built-in AI's opening book:** its first moves come from 32 common openings, picked at random, so games don't all start the same way.

### Playing a game

- **Chess clock:** play untimed or with 1+0, 3+2, 5+0, 10+5, or 15+10. Running out of time loses, unless your opponent has only a king left, in which case it's a draw.
- **Hints:** the **Hint** button highlights a good move for you, up to 5 times a day (online too, on your turn: a hint in an online game makes it unrated).
- **Resign or offer a draw:** against the AI, the computer accepts a draw only when it's losing. In 2-player and online games, the opponent gets an Accept / Decline prompt.
- **Undo:** use the button or press `Z`. Against the AI, it takes back your last move and the AI's reply. Online, it asks your opponent first.
- **On the board:** the last move and a king in check are highlighted. Each player's panel shows the pieces they've captured, the material lead, and their clock.
- **Move log:** moves are written in standard chess notation (`Nf3`, `exd5`, `O-O`, `Qxf7#`, `e8=Q`).

### Review and analysis

When a game ends, you can go back through it:

- **Step through the moves** with the ◀ ▶ buttons, the arrow keys (and Home/End), or by clicking a move in the log.
- **Analyze game** has the AI check every position in the background. It marks moves in the log as `??` (blunder), `?` (mistake), or `?!` (inaccuracy), and shows the score and the better move for each flagged move.

### The coach and opening names

- **Opening names:** the game names the opening you are playing as the moves go.
- **LLM coach (optional):** the hint button and the review can explain a move or a mistake in plain words (English or Vietnamese), such as the plan behind a hint. The explanation is written from facts Stockfish already found; the LLM never chooses or checks moves. It needs a Groq key (see [Installation](#installation--how-to-play)); without one, hints and analysis work as before.

### Settings

**Menu > Settings** has two tabs. Board: board and piece sets, light or dark panel, coordinates, move markers, last-move highlight, animation speed, notation with piece icons. Game: sound and volume, premoves, language. Right-click and drag on the board to draw arrows and marks, and drag a piece to move it.

### Saving and loading games

- **Save PGN** saves the game in PGN, the standard chess game format that most chess sites and apps can open. On the desktop you choose where to save the file; in the browser it downloads.
- **Load PGN** opens a PGN file. You can review the game, or keep playing from the final position (against the AI or a friend).

### Languages

The game speaks English and Vietnamese (Tiếng Việt). **Menu > Language / Ngôn ngữ** (or Settings > Game > Language) switches it at once, and a first visit from a Vietnamese browser or system starts in Vietnamese. Texts that have no translation yet stay English.

### Online play that recovers

Online games can recover from dropped messages and page refreshes. Every move sends the whole game, and a player who falls behind is caught up automatically. After a refresh or restart, the **Rejoin** button puts you back in your last room as the same color.

### Accounts

Click **Sign in** (bottom right of the panel) to create an account with a username, email, and password, or to sign in. You stay signed in until you sign out. With an account:

- **Your games are saved.** Every game you finish while signed in is saved to your account. Open **My games** to load one back for review or analysis, on any device.
- **Stats:** see your wins, losses, and draws against each AI level and online.
- **Premium:** unlimited hints and spaced practice of your mistakes. There are no payments yet; Premium is granted by hand.
- **Names online:** your opponent sees your username and rating instead of "Opponent".
- **Rating and leaderboard:** online games between two signed-in players change both ratings (Elo, starting at 1200), and the leaderboard shows the top 10. A result counts once both players report the same result, or when the losing side reports it, for example by resigning. If the loser just closes the game, the result isn't rated.

### Rules

The game enforces all the rules of chess:

- moves that would leave your own king in check are not allowed, including moves of pinned pieces
- castling, with all its conditions
- en passant
- promotion to any piece
- checkmate and stalemate
- draws by threefold repetition, the 50-move rule, and insufficient material

## En Passant

In chess, the en passant rule allows a pawn to capture an opponent's pawn that has moved two squares forward from its starting position. The capturing pawn moves to the square immediately beyond the captured pawn. Here's how it works:

1. **Initial Position:**

   <img src="docs/screenshots/en-passant-1-initial.png" alt="White pawn on e5, Black pawn on d7" width="400"/>

2. **Opponent's Move:**

   <img src="docs/screenshots/en-passant-2-opponent-move.png" alt="Black plays d7-d5 beside the white pawn" width="400"/>

3. **En Passant Capture:**

   <img src="docs/screenshots/en-passant-3-capture.png" alt="White captures en passant, exd6" width="400"/>

## Pawn Promotion

In chess, pawn promotion occurs when a pawn reaches the eighth rank. The pawn can be promoted to any other chess piece (except a king). Here's how it works:

1. **Reach the Eighth Rank**:

   <img src="docs/screenshots/promotion-1-reach-eighth-rank.png" alt="White pawn on a7, one step from promotion" width="400"/>

2. **Select the Promotion Piece**:

   <img src="docs/screenshots/promotion-2-choose-piece.png" alt="Promotion popup after axb8" width="400"/>

## Installation & How to Play

1. Clone the repository:
   ```bash
   git clone https://github.com/congduytran12/Chess-Playing-AI.git
   cd Chess-Playing-AI/game
   ```

2. Install the dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Optional, for Stockfish: download Stockfish from [stockfishchess.org](https://stockfishchess.org/download/) and either put the program in the repository's `engines/` folder, install it so `stockfish` is on your `PATH`, or set the `STOCKFISH_PATH` environment variable to it. Without it, the desktop game uses its built-in AI.

4. Optional, for the LLM coach: it asks every provider that has a key at the same time and uses the first valid answer, so a slow or failing provider doesn't matter. Set any of these (desktop: environment variables; browser coaching: Vercel environment variables, then redeploy):
   - Groq: `GROQ_API_KEY` ([console](https://console.groq.com/keys)), model `GROQ_MODEL` (default `openai/gpt-oss-120b`)
   - OpenRouter: `OPENROUTER_API_KEY`, model `OPENROUTER_MODEL` (default `nvidia/nemotron-3-ultra`)
   - Google Gemini: `GEMINI_API_KEY`, model `GEMINI_MODEL` (default `gemini-3.8-flash`)
   - Cloudflare Workers AI: `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`, model `CLOUDFLARE_MODEL` (default `@cf/openai/gpt-oss-120b`)

   Each also accepts `<NAME>_API_URL` to override the endpoint. Check the default model IDs against each provider's catalogue. The browser uses `/api/llm`, so the keys are never exposed in the game bundle. The LLM never selects or validates moves.

5. Start the game from the repository root:
   ```bash
   cd ..
   python main.py
   ```

### Building the web version

The browser version is built with [pygbag](https://github.com/pygame-web/pygbag) and deployed on Vercel. To build it yourself, run this from the repository root:

```bash
npm run build
```

The output goes to `game/build/web`. The build also gives the page a loading screen (`tools/loading_screen.py`: a card with a bar that moves and the seconds so far, in Vietnamese or English as the browser is set; the page is not told how much is left, so it shows no percentage) and downloads the Stockfish engines (stockfish.js and the hint engines) into `game/build/web/stockfish/`. Hints only run threads where the page is cross-origin isolated: a host other than Vercel needs the `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: credentialless` headers from `vercel.json`.

Stockfish and stockfish.js are licensed under the GNU GPL v3; the build copies the license next to them (`stockfish/Copying.txt`).

### Setting up accounts

Accounts use [Supabase](https://supabase.com/) for sign-in and storage. The game talks only to the `/api/account` function on Vercel ([api/account.py](api/account.py)), which holds the Supabase key. One-time setup:

1. Create a Supabase project.
2. In the Supabase dashboard, open **SQL Editor**, paste in [supabase/schema.sql](supabase/schema.sql), and run it. This creates the tables and the rating function.
3. In **Authentication > Sign In / Providers**, keep **Email** enabled. With **Confirm email** on, new players must click the link in their email before they can sign in. In that case, set **Authentication > URL Configuration > Site URL** to your game's address so the link opens the game.
4. In Vercel, open the project's **Settings > Environment Variables** and add these two (from Supabase's **Project Settings > API**), then redeploy:
   - `SUPABASE_URL`: the project URL.
   - `SUPABASE_SERVICE_ROLE_KEY`: the service role key. It's secret: keep it out of the code and the repository.

The desktop game uses the deployed site at `https://chess-playing-ai.vercel.app`. To use another deployment, set the `CHESS_API_URL` environment variable.

All sign-ins reach Supabase from Vercel's servers, so they share Supabase's sign-in rate limits. If many players sign in at once, raise the limits in **Authentication > Rate Limits**.

## Controls

- **Move a piece:** click a piece to select it. Its legal moves are highlighted; click one to move there. When a pawn promotes, choose the new piece from the popup.
- **Keyboard:**
  - `Z`: undo
  - `R`: restart
  - arrow keys, `Home`, `End`: step through a finished game
- **Mouse wheel** over the move log: scroll through earlier moves.
- **After the game:** click the board to start a new game. When you're reviewing earlier moves, step to the end first.
- **Online:**
  1. Choose **Online Multiplayer** in the Mode dropdown and pick a clock.
  2. The host clicks **Host (White)** and shares the room code shown.
  3. The opponent types the code and clicks **Join (Black)**.

## Credits

- [Pygame](https://www.pygame.org/) for graphics, input, and sound.
- [pygbag](https://github.com/pygame-web/pygbag) for running the game in the browser.
- Online games are relayed through [ntfy.sh](https://ntfy.sh/).
- Accounts are stored with [Supabase](https://supabase.com/).
- The puzzles come from the [Lichess puzzle database](https://database.lichess.org/#puzzles) (CC0). `tools/make_puzzles.py` picks them into `game/puzzles.txt`.
- The game's text uses the [Liberation Serif](https://github.com/liberationfonts/liberation-fonts) font, and Liberation Sans for the buttons in Vietnamese (SIL Open Font License, see `game/fonts/`).

## Contributing

Contributions are welcome. If you have ideas, find a bug, or want to suggest an improvement, open an issue or a pull request on GitHub.
