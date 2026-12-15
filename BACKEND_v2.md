# J.A.R.V.I.S Backend Spec v2 (draft for approval)

## 1. Goal
A personal assistant and portfolio project, running on Windows 11 (RTX 4060 8GB, 16GB RAM).

It can chat by text or voice, open approved apps and websites, search the web, help with code, control a browser and answer "what's due?".

**Not included:** wake word, full mouse and keyboard control, multiple agents, new reminder system (Hermes already does this).

## 2. Design
- **Backend:** Python, FastAPI, SQLite. It also serves the frontend, so both share one address.
- **One assistant with tools.** Add agents only if it struggles.
- **Models:** LM Studio by default. A free cloud model for coding and hard questions.
- **Privacy rule:** files and logged-in web pages stay local unless you approve sending them.
- **Model switching:** you choose (local or cloud). Automatic routing can come later.
- **Streaming:** replies stream over one connection. No separate WebSocket at first.

## 3. Tools and approval

| Tool | Approval |
|---|---|
| Open an app or site from your allowed list | No |
| Web search | No |
| Read files in allowed folders | No |
| Read upcoming deadlines from the D2L calendar link | No |
| Browser: open and read pages | No |
| Browser: click or type | Yes |
| Browser: send, buy, submit, delete | Yes, every time |
| Edit files | Yes, shows the change first |
| Run a command | Yes, shows the exact command |

"Click or type" always asks because the code cannot reliably tell a harmless button from a risky one.

## 4. Browser
- A second Chrome profile, controlled with Playwright.
- You sign in once, only to the accounts JARVIS needs. No banking or main email.
- Some sites block sign-in from automated browsers. Test this early.

## 5. Security
- Only reachable from your own PC.
- Secret token, plus host and origin checks.
- Text from web pages and files is treated as information, never as instructions. This reduces risk but does not remove it; approvals are the main protection.
- Keys and the D2L link stay in `.env`, never in Git.
- Every tool action is logged.

## 6. Frontend changes
The look stays the same.

| Current | Change |
|---|---|
| `send()` shows a fixed placeholder reply | Call the backend and stream the reply |
| CPU, GPU, RAM bars have fixed widths | Show real values |
| Model, speed, "LOCAL API READY", endpoint are hardcoded | Show real status (may need a few `id`s in the HTML) |
| "ENCRYPTED LINK" and "UI PROTOTYPE" text | Make it accurate |
| Voice button is a placeholder | Turn voice mode on and off |
| `listening`, `thinking`, `speaking` styles | Connect to real states |
| **No approval screen** | **Add one small card in the chat panel, in the same style (only new UI)** |

## 7. Build phases

| Phase | Done when |
|---|---|
| 1. Chat | You type and a local reply streams in; offline errors show clearly; token checks work |
| 2. Basic tools | It opens apps and sites and searches the web; actions are logged |
| 3. Approvals and code | It edits a file or runs a command only after you approve |
| 4. Cloud model and deadlines | You can switch models; "what's due this week?" works |
| 5. Voice | You speak, it replies aloud |
| 6. Browser | It completes a simple task in the second profile |
| 7. Polish | Real telemetry, auto-start with Windows, README, demo |

Each phase is tested before the next. You start it manually until phase 7.

## 8. To decide during the build
- Which local and cloud models (check what's current and test tool calling).
- Which free web search service.
