# Agency / MSP discovery interviews: kit

**Goal:** find out, before building more, whether agencies and managed-service providers that run AI for several clients have a real, paid problem that FacykeOS solves. Target: 10-15 conversations, 3 design partners.

**Hypothesis to test:** "A self-hosted, white-label platform that keeps each client's AI agents and data separate, and produces a monthly proof-of-value report per client, is worth a recurring fee to agencies."

**Stop rule:** if fewer than 3 of the first 12 interviewees show real pull (see scoring), pause new FacykeOS features and revisit the direction.

## Who to talk to
- Agencies or consultants that already deliver AI or automation for 3+ clients (chatbots, workflows, reporting, lead follow-up).
- IT managed-service providers adding AI services.
- Avoid friends and people who "might one day". Look for someone who has already paid or been paid for AI work.
- Mix of countries on purpose; do not target by country or industry.

## How to find them
Your own network, LinkedIn searches ("AI automation agency", "managed service provider AI"), agency communities, and the people who star or fork the repo. Short message: "I'm researching how agencies run AI for several clients. 20 minutes, no pitch."

## Interview (20-30 minutes). Ask about the past, not the future.
1. What AI or automation work do you do for clients today? How many clients?
2. Walk me through the last client you set one up for. What took the longest?
3. What tools do you use to run it (n8n, custom code, a platform)? What do you pay for them?
4. How do you keep one client's data and prompts separate from another's? Has a client asked about this?
5. How do you show a client what the AI did and whether it was worth it? How often? How long does that take you?
6. Have you had an AI mistake reach a client or a client's customer? What happened?
7. Do clients ask where their data lives, or which AI provider is used? Has it lost you a deal?
8. How do you charge clients today? What do you pay per client in model/API costs?
9. What have you tried to fix any of the above, and why did it not work?
10. If a tool did this well, what would it have to do on day one for you to switch? What would you pay per month, and what would be too much?

Do **not** describe FacykeOS until the end. Then show the demo (the client-facing console gives demo links) and ask: "Would you use this on a real client in the next 30 days? What is missing?"

## Scoring (after each call; 0-2 each)
| Signal | 0 | 1 | 2 |
|---|---|---|---|
| Pain is current (they have had the problem in the last 3 months) | no | some | yes, with an example |
| Already spends money or time on it | no | some | clear numbers |
| Multi-client isolation or reporting matters to them | no | maybe | asked for it unprompted |
| Would trial it on a real client within 30 days | no | maybe | yes, named client |
| Would pay a recurring fee | no | maybe | named an amount |

**Pull = total of 7 or more.** Record every call in the table below.

| # | Date | Company type | Clients served | Score /10 | Strongest quote | Objection | Next step |
|---|---|---|---|---|---|---|---|

## Design-partner offer (paid pilot)
Six-week pilot on one real client: EUR 790 fixed, installed together on the partner's server, two or three success measures agreed on day one, a 30-minute check-in each week, permission to learn from usage (never client data), and a testimonial if it works. Then Agency Partner (EUR 49/month incl. 5 active clients) or stop. No exclusivity. A free pilot does not count as demand.

## What to measure
Top 3 pains in their own words; price they named; which of these they asked for first: reporting, model choice (OpenAI/local), integrations, approvals; any blocker (Windows, Streamlit look, hosting).
