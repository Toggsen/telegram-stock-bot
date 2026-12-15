# Setup: Telegram stock bot

This fork of [daily_stock_analysis](https://github.com/ZhuLinsen/daily_stock_analysis) is set up for **US and German (Xetra) stocks**, **English reports** and **Telegram**. It runs for free on GitHub Actions three times every trading day. Nothing runs on your own computer.

> The bot's buy / hold / sell signals are AI opinions based on prices and news. They are not reliable predictions and not financial advice. You decide and trade in Trade Republic yourself.

## What you need (all free)

| What | Where to get it | Saved in GitHub as |
| --- | --- | --- |
| Telegram bot token | Telegram app: chat with **@BotFather**, send `/newbot`, follow the steps, copy the token | Secret `TELEGRAM_BOT_TOKEN` |
| Your Telegram chat ID | Send any message to your new bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and copy the number after `"chat":{"id":` | Secret `TELEGRAM_CHAT_ID` |
| Gemini API key (AI model) | [Google AI Studio](https://aistudio.google.com/apikey), sign in with a Google account, "Create API key" | Secret `GEMINI_API_KEY` |
| News search key (recommended) | [Tavily](https://tavily.com) free plan, copy the API key | Secret `TAVILY_API_KEYS` |
| Your watchlist | See below | Secret `STOCK_LIST` |

## Step by step

1. In this repository open **Settings -> Secrets and variables -> Actions**.
2. On the **Secrets** tab, click **New repository secret** once for each row of the table above.
3. Open the **Actions** tab and click **I understand my workflows, go ahead and enable them**.
4. Still in **Actions**, click **每日股票分析** (the daily stock analysis workflow) on the left, then **Run workflow** -> **Run workflow**. Tick "force run" if the market is closed. After a few minutes a report should arrive in Telegram.

## Watchlist format

Comma-separated, no spaces:

- **US stocks:** the normal ticker, e.g. `AAPL`, `NVDA`, `MSFT`.
- **German stocks:** Xetra ticker plus `.DE`, e.g. `SAP.DE`, `RHM.DE` (Rheinmetall), `SIE.DE` (Siemens), `P911.DE` (Porsche). Look up a ticker on [finance.yahoo.com](https://finance.yahoo.com) if unsure.

Example: `AAPL,NVDA,MSFT,SAP.DE,RHM.DE,SIE.DE`

Keep the list to about 20 to 30 stocks so the free Gemini quota is enough.

**Privacy:** this repository is public. Secrets stay hidden (also in logs), so keep `STOCK_LIST` as a secret, not a variable. The run logs themselves are public.

## Schedule

Monday to Friday at 08:30, 14:45 and 20:15 UTC. In German time that is 09:30, 15:45 and 21:15 in winter, one hour later in summer: after Xetra opens, after the US opens, and shortly before the US closes. GitHub can start runs a few minutes late. Change the times in `.github/workflows/00-daily-analysis.yml` (`cron` lines).

## Market scanner

Before each run the bot checks all **DAX 40** and **Nasdaq 100** stocks and adds the biggest movers of the latest trading day (up to 5) to that run's analysis. A stock is picked when it moved at least 4% up or down, or at least 2% with more than 2.5x its usual trading volume. Stocks already on your watchlist are skipped. The run log shows "Market scanner picks: ...".

Index members change a few times a year. The lists are in `src/services/market_scanner.py`; symbols Yahoo no longer knows are skipped.

## AI model: DeepSeek (cheap, paid) with Gemini as backup

1. Create an account at [platform.deepseek.com](https://platform.deepseek.com) and top up a small amount (for example 5 USD). DeepSeek is prepaid, so it can never spend more than your balance.
2. **API keys -> Create new API key**, copy it (it is shown only once).
3. In GitHub, add the secret `DEEPSEEK_API_KEY` with that key.
4. On the **Variables** tab add `LITELLM_MODEL` = `deepseek/deepseek-flash` and `LITELLM_FALLBACK_MODELS` = `gemini/gemini-3.5-flash-lite`.

If DeepSeek fails (for example the balance runs out), the bot falls back to the free Gemini model. To go back to Gemini only, delete the two variables.

## Optional settings (Variables tab)

| Variable | Default | Meaning |
| --- | --- | --- |
| `REPORT_LANGUAGE` | `en` | `en` English, `zh` Chinese |
| `MARKET_REVIEW_REGION` | `us,de` | Market overview at the top of each report |
| `REPORT_TYPE` | `simple` | `full` for longer reports |
| `SCANNER_ENABLED` | `true` | `false` turns the market scanner off |
| `SCANNER_MAX_PICKS` | `5` | Most extra stocks per run |
| `SCANNER_MIN_MOVE_PCT` | `4` | Daily move in % that counts as big |
