# EU processing for model requests

By default FacykeOS sends model requests to Anthropic's API, which has no EU-only processing option. With
`MODEL_PROVIDER=vertex-eu` they go to Claude on Google Vertex AI, on its European Union multi-region endpoint
(`aiplatform.eu.rep.googleapis.com`), which Google routes only to regions in the EU. The setting is off by default.

**Not yet tried against a real Google Cloud project.** The automated tests check the address and request FacykeOS sends,
not that Google accepts them. Run the check below before you promise anything to a client.

## What it covers, and what it does not

Covered: every Claude request (agents, chat, tool steps, evals, memory consolidation, Cortex).

Not covered, because these go where you configure them:

- **Web search and page reading** (DuckDuckGo, Brave, Tavily, NewsAPI and the pages opened)
- **Connectors** (Slack, GitHub, remote MCP servers and so on)
- **Email** (your SMTP server) and **Supabase sync**
- **Where FacykeOS itself runs** and keeps its database: host it in the EU if the data must stay there

This is a technical setting, not a compliance statement. Data retention and contract terms are between you and Google:
see [Google's data governance page](https://cloud.google.com/vertex-ai/generative-ai/docs/data-governance).

## Set it up

1. In a Google Cloud project with billing, enable the Vertex AI API.
2. In Model Garden, enable **Claude Sonnet 5.5** and **Claude Haiku 5.5** (plus any other model you choose in FacykeOS)
   and check that each lists the `eu` location.
3. Give the identity FacykeOS runs as the **Vertex AI User** role (`roles/aiplatform.user`).
4. Give FacykeOS that identity's credentials:
   - on your own computer: `gcloud auth application-default login`
   - on a server or in Docker: a service account key file. Keep it **outside the project folder** (so it is never built
     into the image), mount it read-only and set `GOOGLE_APPLICATION_CREDENTIALS` to its path inside the container. Set
     that variable in the environment; outside Docker, putting it in `.env` has no effect.
5. In `.env`:

       MODEL_PROVIDER=vertex-eu
       VERTEX_PROJECT_ID=your-project-id

6. Restart FacykeOS. `ANTHROPIC_API_KEY` is not used and can be left blank.

## Check it

Run one agent, then open **Observability > Spend and Limits**: the run is listed with its model. In the Google Cloud
console, the request count for the Vertex AI API goes up. An error names what is missing (credentials, the role, or a
model that is not enabled). FacykeOS does not fall back to Anthropic's API.

## Cost

The EU endpoint costs 10% more than the global list price. FacykeOS adds that to its built-in prices; Google bills you,
so check the figures against your invoice. `CLAUDE_PRICE_IN_PER_MTOK` and `CLAUDE_PRICE_OUT_PER_MTOK`, if set, are used
as they are. Spend already recorded keeps its old figure.

## Turn it off

Blank `MODEL_PROVIDER` and restart.
