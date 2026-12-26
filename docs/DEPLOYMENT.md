# Run it every day on a server

These steps use Ubuntu 24.04. Any small server works if you use a hosted model. To run an 8B model with Ollama on the same server, allow at least 8 GB of memory.

## 1. Install

The app gets its own user, so it cannot read the rest of the server.

```bash
sudo apt update && sudo apt install -y python3-venv git
sudo adduser --system --group --home /opt/househack --shell /usr/sbin/nologin househack
sudo -u househack git clone https://github.com/rageest2023/househack-crew.git /opt/househack/app
cd /opt/househack/app
sudo -u househack python3 -m venv .venv
sudo -u househack .venv/bin/pip install -e .
sudo -u househack cp .env.example .env
sudo -u househack cp config/buyer.example.yaml config/buyer.yaml
sudo chmod 600 .env config/buyer.yaml
sudo nano .env
sudo nano config/buyer.yaml
```

Test it:

```bash
sudo -u househack .venv/bin/househack check-llm
sudo -u househack .venv/bin/househack scan
```

If the repository is private, clone it to your own computer and copy the folder to the server instead.

## 2. Scan daily

The timer runs at 7 AM New York time. Edit `deploy/househack-scan.timer` to change that.

```bash
sudo cp deploy/*.service deploy/*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now househack-scan.timer househack-dashboard.service
```

See the last run with `journalctl -u househack-scan -n 50`.

## 3. Open the dashboard

**Do not open port 8501 to the internet.** The dashboard listens only on the server itself. From your own computer, run this and leave it open:

```bash
ssh -L 8501:127.0.0.1:8501 you@your-server
```

Then go to http://127.0.0.1:8501.

For access from a phone, use a private network such as Tailscale or WireGuard, or put the dashboard behind a web server with HTTPS. Without HTTPS, the password can be read in transit. In both cases set `DASHBOARD_PASSWORD`, and start the dashboard with `--host` set to the private address.

## 4. Protect the server

- Sign in with SSH keys and turn off password sign-in.
- Allow only SSH through the firewall: `sudo ufw allow OpenSSH && sudo ufw enable`.
- Set a spending limit in your LLM provider's account.
- If a key was ever exposed, replace it. Deleting it from a file is not enough.
