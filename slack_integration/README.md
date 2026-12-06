# Slack setup

Slack is optional and starts disabled. The analysis publishes local results and queues configured notifications for a separate worker to deliver.

1. In Slack, create an app from [manifest.yaml](manifest.yaml), then install it to the workspace. `chat:write` posts cards and replies. `files:write` attaches patrol exports. Socket Mode is declared for future inbound features. Outbound delivery uses the Web API and requires no app-level token or public endpoint.
2. Invite the app to each destination and copy the channel ID from its details. Use the IDs for the alerts, patrol, and errors channels in your local `.env`. For a one-way destination, you can configure its Slack incoming webhook instead. Webhooks support cards only.
3. From the project root, install the optional SDK and copy the example.

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r .\slack_integration\requirements.txt
   Copy-Item .env.example .env
   ```

4. Set `SLACK_ENABLED=1` after filling in the bot token and channel IDs or incoming webhooks. See [.env.example](../.env.example) for the configuration. Keep credentials in your local `.env` or process environment.

With Slack disabled or no destinations configured, the analysis runs without a delivery worker or a Slack API connection.
