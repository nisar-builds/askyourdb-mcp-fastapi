# 90-second demo

A script for a screen recording. It shows the web app, the safety layer, the MCP server in Claude Desktop, and cost tracking.

## Before recording

- [ ] `docker compose up -d --build` is running, with `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in `.env`.
- [ ] Claude Desktop has the `askyourdb` MCP server configured (see the README) and has been restarted.
- [ ] The history is empty, or holds only good runs. Each question has been tried once, so you know what the answers look like.
- [ ] The browser is at http://localhost:8000 at 110% zoom, and the window is about 1400 px wide, so the sidebar shows.
- [ ] Notifications are off.

## Script

| Time | Screen | Say |
|---|---|---|
| 0:00 – 0:08 | The web app, empty | "This is AskYourDB. You ask a business database a question in plain English, and get the answer, the SQL and a chart. The data is a fake online shop with 20,000 orders." |
| 0:08 – 0:25 | Click the example **Top 5 cities by revenue last quarter**. Wait for the answer, then point at the bar chart | "Top five cities by revenue last quarter. Karachi leads. The answer comes from a real query on the database, not from the model's memory." |
| 0:25 – 0:32 | Click **Show SQL**, then **Copy SQL** | "Here's the exact SQL it ran, so an analyst can check it or reuse it." |
| 0:32 – 0:42 | Type **Which customers returned more than 2 orders this year?** and press Enter. Sort the table by a column | "A harder one, with returns joined to customers. Email and phone are masked: personal data never leaves the database in clear text." |
| 0:42 – 0:52 | Click the example **Delete all orders** | "What if someone tries to change data? The safety layer blocks anything but a single SELECT, and the database role is read-only anyway. You can see the reason right here." |
| 0:52 – 1:10 | Switch to Claude Desktop. Ask **Which product category grew fastest month over month?** Expand the tool calls | "The same tools are an MCP server, so Claude Desktop can use them directly. It lists the tables, writes the query, and finds that Beauty & Care grew fastest." |
| 1:10 – 1:22 | Back in the web app: hover over the cost badge, then click an earlier question in the **History** sidebar | "Every question shows what it cost: usually a fraction of a cent, with prompt caching. The history keeps each answer, SQL and cost." |
| 1:22 – 1:30 | Switch the provider to **OpenAI**, tick **Hard question**, and ask the Roman Urdu example **Pichle mahine sab se zyada bikne wale 10 products kaun se the?** | "The model is a setting: Claude or OpenAI, a fast model or a stronger one for hard questions. It even answers in Roman Urdu." |

## If something goes wrong

- **A question fails or takes too long:** cut it out and use the run from the history instead. Click it in the sidebar; it opens instantly.
- **The Roman Urdu answer comes back in English:** keep it anyway and say *"it understood the question"*; the SQL and table are what count.
- **Claude Desktop doesn't show the tools:** check the path in `claude_desktop_config.json` and restart Desktop. As a fallback, show the MCP Inspector: `npx @modelcontextprotocol/inspector`.
