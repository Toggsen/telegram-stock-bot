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

Monday to Friday at 08:30 and 14:45 UTC. In German time that is 09:30 and 15:45 in winter, one hour later in summer: after Xetra opens and after the US opens. GitHub can start runs a few minutes late. Change the times in `.github/workflows/00-daily-analysis.yml` (`cron` lines).

## Market scanner

Before each run the bot checks the charts of all **DAX 40** and **Nasdaq 100** stocks (about 140) and adds up to 25 of them to that run's full AI analysis, on top of your watchlist. First come the biggest movers of the latest trading day (at least 4% up or down, or at least 2% with more than 2.5x the usual volume), then the strongest uptrends (5-day gain, price above its 20-day average, 20-day average above the 50-day average and rising). Stocks already on your watchlist are skipped. The run log shows "Market scanner picks: ...".

With 14 watchlist stocks a run analyses about 40 stocks and takes about 10 minutes. With DeepSeek that is roughly 5-10 USD a month for two runs a day. The free Tavily plan (1,000 searches a month) runs out after a few days at this size; news then comes from the free Yahoo headlines. Set `SCANNER_MAX_PICKS` lower to save costs.

Index members change a few times a year. The lists are in `src/services/market_scanner.py`; symbols Yahoo no longer knows are skipped.

## AI model: DeepSeek (cheap, paid) with Gemini as backup

1. Create an account at [platform.deepseek.com](https://platform.deepseek.com) and top up a small amount (for example 5 USD). DeepSeek is prepaid, so it can never spend more than your balance.
2. **API keys -> Create new API key**, copy it (it is shown only once).
3. In GitHub, add the secret `DEEPSEEK_API_KEY` with that key.
4. On the **Variables** tab add `LITELLM_MODEL` = `deepseek/deepseek-flash` and `LITELLM_FALLBACK_MODELS` = `gemini/gemini-3.5-flash-lite`.
5. Also on the **Variables** tab add `LITELLM_CONFIG` = `./litellm_config.yaml` and `LITELLM_CONFIG_YAML` with this text. It turns off DeepSeek's "thinking" mode, which is on by default and otherwise often leaves the answer empty:

```yaml
model_list:
  - model_name: deepseek/deepseek-flash
    litellm_params:
      model: deepseek/deepseek-flash
      api_key: os.environ/DEEPSEEK_API_KEY
      extra_body:
        thinking:
          type: disabled
  - model_name: gemini/gemini-3.5-flash-lite
    litellm_params:
      model: gemini/gemini-3.5-flash-lite
      api_key: os.environ/GEMINI_API_KEY
```

If DeepSeek fails (for example the balance runs out), the bot falls back to the free Gemini model. To go back to Gemini only, delete these four variables.

## Telegram message: top picks only

By default each run sends **one short message** with only the stocks that have a buy signal and a score of at least 65, best first (at most 5): price, move today, target and a one-line reason. If no stock qualifies, the message is a single line saying so. There is no market overview.

To get the full reports for every stock and the market overview again, set the variable `TOP_PICKS_ONLY` = `false`.

## Your holdings

Add a secret `HOLDINGS` with the stocks you own, separated by commas. You can add the buy price after `@`, for example `SAP.DE@182.5,NVDA,RHM.DE@1450`. The bot then:

- always analyses these stocks
- marks a pick with "you own it"
- adds a "Your stocks looking weak" part when one of them has a sell signal or a score below 40 (`HOLDINGS_WARN_SCORE`)
- shows how much a stock is up or down since you bought it, if you gave the price
- uses them in the chat when you ask about "my stocks"

The repository is public, so its run logs can be seen by anyone. They show the tickers that were analysed, but never your buy prices.

## Track record

Every pick is saved with its price on the `bot-data` branch (`track_record.csv`). Each message ends with one line on how the picks of the last 30 days did since they were picked: how many went up, the average change, and the best and worst one.

## News

The analysis reads recent finance news for every stock. Without any key it uses free Yahoo Finance headlines. For better coverage add a free [Tavily](https://tavily.com) key as the secret `TAVILY_API_KEYS`; Tavily is then used first and Yahoo stays as the backup.

## Timing (Scheduler workflow)

GitHub's own timer (cron) has not started any run in this copied repository, so the **Scheduler** workflow keeps the bot on time. It runs for about 5.5 hours, answers chat messages every minute, starts the daily analysis at 08:30 and 14:45 UTC on weekdays, and then starts its own next run. If it ever stops (for example after a GitHub outage), open **Actions -> Scheduler -> Run workflow** once. To stop everything, disable the Scheduler and the daily analysis workflows.

## Chat with the bot

Send the bot a question in Telegram, for example "How does NVDA look for the next few days?". GitHub checks for new messages about every 5 minutes, day and night, so answers take a few minutes. `/analyze SAP.DE` sends the full analysis of one stock, `/help` shows the commands. The bot answers only your own chat (`TELEGRAM_CHAT_ID`).

Turn it on with the variable `TELEGRAM_CHAT_ENABLED` = `true`, and off by deleting it or setting `false`.

## Optional settings (Variables tab)

| Variable | Default | Meaning |
| --- | --- | --- |
| `REPORT_LANGUAGE` | `en` | `en` English, `zh` Chinese |
| `MARKET_REVIEW_REGION` | `us,de` | Market overview at the top of each report |
| `REPORT_TYPE` | `simple` | `full` for longer reports |
| `TELEGRAM_CHAT_ENABLED` | off | `true` turns the Telegram chat on |
| `YAHOO_NEWS_ENABLED` | `true` | `false` turns off the free Yahoo news |
| `HOLDINGS_WARN_SCORE` | `40` | Score below which a stock you own is flagged |
| `TOP_PICKS_ONLY` | `true` | `false` sends the full report for every stock plus the market overview |
| `TOP_PICKS_MIN_SCORE` | `65` | Lowest score (0-100) that counts as a strong buy |
| `TOP_PICKS_MAX` | `15` (workflow) | Most picks in one message |
| `SCANNER_ENABLED` | `true` | `false` turns the market scanner off |
| `SCANNER_MAX_PICKS` | `25` | Most extra stocks per run (movers first, then strongest uptrends) |
| `SCANNER_MIN_MOVE_PCT` | `4` | Daily move in % that counts as big |
