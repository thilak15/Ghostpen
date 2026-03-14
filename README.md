# AI Social Media Automation System

A multi-agent AI system that researches AI topics daily, generates platform-specific posts for **Instagram** and **Dev.to**, optimizes them for virality, sends them for human approval via **Telegram**, and publishes only after confirmation.

## Tech Stack

- **Python 3.11+** with **LangGraph** for multi-agent orchestration
- **Google Gemini 2.5 Flash** for content generation (free tier available)
- **Google Imagen 3** for image generation ($0.03/image)
- **Telegram Bot** for approval workflow (free)
- **FastAPI** for dashboard and webhooks
- **PostgreSQL** for persistence
- **Docker** for deployment

## 6 Daily Post Categories

| Category | Sources |
|---|---|
| New AI Papers | arXiv, HuggingFace Daily Papers, Semantic Scholar |
| AI Methodologies | arXiv, Semantic Scholar, Papers With Code |
| Trending AI Topics | Google Trends, Reddit, Hacker News |
| AI Architectures | arXiv, GitHub Trending |
| Software Dev with AI | Dev.to, HN, GitHub, TechCrunch |
| AI Startups & Trends | Product Hunt, TechCrunch, VentureBeat |

## Quick Start

### 1. Clone and configure

```bash
cp .env.example .env
# Edit .env with your API keys
```

### 2. Run with Docker

```bash
docker-compose up --build
```

### 3. Run locally

```bash
pip install -r requirements.txt
python -m src.main
```

### 4. Set up Telegram Bot

1. Message [@BotFather](https://t.me/BotFather) on Telegram
2. Send `/newbot` and follow the prompts
3. Copy the token to `TELEGRAM_BOT_TOKEN` in `.env`
4. Send a message to your bot, then get your chat ID from `https://api.telegram.org/bot<TOKEN>/getUpdates`
5. Set `TELEGRAM_CHAT_ID` in `.env`

### 5. Instagram Setup (manual)

1. Create a Facebook Page
2. Convert Instagram to Professional (Business/Creator) account
3. Link Instagram to Facebook Page
4. Create Meta Developer App at developers.facebook.com
5. Request `instagram_business_content_publish` permission
6. Generate long-lived access token

## Architecture

```
Scheduler (APScheduler)
    |
    v
Research Agent --> Content Generator --> SEO Optimizer --> Approval (Telegram) --> Publisher
    |                                                                                |
    v                                                                                v
[arXiv, HF, Reddit,                                                    [Instagram, Dev.to]
 Google Trends, HN,
 RSS feeds, etc.]
```

## Dashboard

Access the approval dashboard at `http://localhost:8000/dashboard` to review, approve, or reject pending posts.

## Estimated Cost

~$0.25/day or ~$8/month (Gemini Flash + Imagen 3 only, everything else is free).
