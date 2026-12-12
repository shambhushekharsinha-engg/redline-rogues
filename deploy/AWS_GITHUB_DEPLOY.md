# Pushing to GitHub & Hosting REDLINE ROGUES v7.0 on Amazon AWS

## Part 1: Push Cleanly to GitHub (Windows PowerShell)
```powershell
cd c:\RedLine-Rogues\redline-rogues
git init
git add .
git commit -m "feat: Redline Rogues v7.0 1-Year Grand Saga + High-Fantasy GTA Open City + AWS Ready"
git branch -M main
git remote add origin https://github.com/<your-username>/redline-rogues.git
git push -u origin main
```
*GitHub Actions (`.github/workflows/ci.yml`) will automatically run all 22 automated tests and verify the Docker build on every push.*

---

## Part 2: Hosting on Amazon AWS (2 Recommended 2026 Options)

> **Important AWS Note:** Do **not** use AWS App Runner—AWS closed App Runner to new customers on April 30, 2026, and App Runner does not support WebSockets (`/ws/squad` & `/ws/world`). Use **Option A (Amazon EC2 + Docker Compose + Caddy)** for the simplest all-in-one Web + WebSockets + Telegram Bot setup, or **Option B (Amazon ECS Express Mode)** for serverless auto-scaling containers.

### Option A: Amazon EC2 / Lightsail (Best All-in-One: Runs 3D Web + WebSockets + Telegram Bot + Auto-HTTPS)
1. **Launch an Ubuntu 24.04 EC2 instance** (`t3.small` or Free-Tier `t3.micro`/`t2.micro`) in **ap-south-1 (Mumbai)** for lowest latency in India.
2. **Open Security Group Inbound Ports:** `22` (SSH), `80` (HTTP), `443` (HTTPS).
3. **SSH into your EC2 server and install Docker:**
   ```bash
   sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
   sudo usermod -aG docker $USER
   newgrp docker
   ```
4. **Clone your GitHub repo and configure `.env`:**
   ```bash
   git clone https://github.com/<your-username>/redline-rogues.git
   cd redline-rogues
   cp backend/.env.example backend/.env
   nano backend/.env
   # Set APP_SECRET, DATABASE_URL, REFRESH_ENCRYPTION_KEY_ID, REFRESH_ENCRYPTION_KEYS,
# TELEGRAM_BOT_TOKEN, SUDO_IDS, ALLOWED_ORIGINS, and FRONTEND_URL=https://yourdomain.com (or http://<EC2-IP>)
   ```
5. **Launch the full production stack (Web + API + WebSockets + Telegram Bot + Caddy HTTPS):**
   ```bash
   # With a custom domain pointed to EC2 Public IP (automatic free Let's Encrypt HTTPS!):
   DOMAIN=play.yourdomain.com docker compose -f docker-compose.prod.yml up -d --build

   # OR quick launch using raw EC2 Public IP over HTTP port 80:
   DOMAIN=:80 docker compose -f docker-compose.prod.yml up -d --build
   ```
6. **Verify live health:**
   ```bash
   curl http://localhost/api/health
   docker compose -f docker-compose.prod.yml logs -f
   ```

### Option B: Amazon ECS Express Mode (Managed Fargate + ALB + HTTPS + WebSockets)
1. Create an **Amazon ECR** repository (`redline-rogues-api`) and push your Docker image:
   ```bash
   aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin <ACCOUNT_ID>.dkr.ecr.ap-south-1.amazonaws.com
   docker build -t redline-rogues-api .
   docker tag redline-rogues-api:latest <ACCOUNT_ID>.dkr.ecr.ap-south-1.amazonaws.com/redline-rogues-api:latest
   docker push <ACCOUNT_ID>.dkr.ecr.ap-south-1.amazonaws.com/redline-rogues-api:latest
   ```
2. Open **Amazon ECS Console → Express Mode → Create**, paste your ECR image URI, set Port `8000`, health check path `/api/health`, and add your environment variables (`RR_ENV=production`, `DATABASE_URL`, `APP_SECRET`, `REFRESH_ENCRYPTION_KEY_ID`, `REFRESH_ENCRYPTION_KEYS`, `ALLOWED_ORIGINS`, `FRONTEND_URL`, `DOMAIN`, `TELEGRAM_BOT_TOKEN`, `SUDO_IDS`).
3. ECS Express Mode automatically provisions an **Application Load Balancer (ALB)** with native **HTTPS & WebSocket support**!
