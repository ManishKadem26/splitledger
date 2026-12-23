# Deploy to AWS

One EC2 instance running the same containers as your laptop, with Caddy in front for HTTPS. This
suits a campus-sized app and costs one small server. [Growing beyond one
server](#growing-beyond-one-server) covers what to change later.

You need an AWS account and a domain name you control. AWS charges for the instance, disk and
public IP address, so set up a billing alert first.

## 1. Create the server

In the EC2 console, launch an instance:

- **Image:** Ubuntu Server 24.04 LTS, x86
- **Type:** `t3.small` (2 GB memory). Less is not enough to build and run everything
- **Disk:** 20 GB gp3, encrypted
- **Security group:** SSH (22) from *My IP* only; HTTP (80) and HTTPS (443) from anywhere.
  Do not open any other port
- **Advanced details → Metadata version:** V2 only

Allocate an Elastic IP, attach it, and point your domain's `A` record at it.

## 2. Prepare it

```bash
ssh -i KEY.pem ubuntu@ELASTIC_IP

curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu

# Swap, so that building the web app does not run out of memory
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

exit        # log in again so that the docker group applies
```

## 3. Configure

```bash
git clone https://github.com/YOU/splitledger.git && cd splitledger

umask 077   # the file is readable only by you
cat > .env <<EOF
DOMAIN=splitledger.example.com
POSTGRES_PASSWORD=$(openssl rand -hex 24)
JWT_SECRET=$(openssl rand -hex 32)
GRAFANA_PASSWORD=$(openssl rand -hex 16)
WEB_PORT=8080
COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml
EOF
```

Keep a copy of these values in a password manager. `COMPOSE_FILE` makes every `docker compose`
command on this server use the production settings.

Postgres only reads its password when it first creates the database. Changing it later also
needs `ALTER ROLE`.

## 4. Start and check

```bash
docker compose up --build -d
docker compose ps
curl -fsS https://splitledger.example.com/api/openapi.json | head -c 80
docker compose run --rm reconciler python -m app.ops.reconcile
```

If HTTPS does not work, run `docker compose logs caddy`. The usual causes are DNS that has not
updated yet, or port 80 being closed.

Grafana and Prometheus are not on the internet. Reach them through SSH, then open
http://localhost:3000:

```bash
ssh -i KEY.pem -L 3000:localhost:3000 -L 9090:localhost:9090 ubuntu@ELASTIC_IP
```

## 5. Back up

Create a private S3 bucket with versioning and a rule that expires old copies. Give the instance
an IAM role that allows only `s3:PutObject` on that bucket, so no AWS keys are stored on the
server and a stolen server cannot read or delete old backups. Install the AWS CLI, then:

```bash
cat > ~/backup.sh <<'EOF'
#!/bin/bash
set -euo pipefail
cd ~/splitledger
file=/tmp/splitledger-$(date +%F).dump
docker compose exec -T db pg_dump -U splitledger -Fc splitledger > "$file"
aws s3 cp "$file" s3://YOUR_BUCKET/
rm "$file"
EOF
chmod 700 ~/backup.sh
(crontab -l 2>/dev/null; echo '30 20 * * * ~/backup.sh >> ~/backup.log 2>&1') | crontab -
```

That runs daily at 20:30 UTC, which is 02:00 in India.

**Test the restore**, now and once a month. A backup you have never restored is only a hope.

```bash
docker compose exec db createdb -U splitledger restore_test
docker compose exec -T db pg_restore -U splitledger -d restore_test --exit-on-error < BACKUP.dump
docker compose run --rm -e POSTGRES_DB=restore_test reconciler python -m app.ops.reconcile
docker compose exec db dropdb -U splitledger restore_test
```

## Update and roll back

```bash
~/backup.sh                                    # first, if the update has a migration
git pull && docker compose up --build -d      # a few seconds of downtime
```

To roll back the code, check out the last good commit and run the same `up` command. Migrations
are not undone automatically, so write each one to also work with the previous version of the
code: add columns first, and remove old ones in a later release.

## Before real students use it

- [ ] `DEMO_WALLET_ENABLED` is off, or everyone knows the money is pretend
- [ ] A restore has been tested
- [ ] SSH works only from your address, and with keys only
- [ ] An outside uptime check watches the site, since Prometheus cannot report its own server
- [ ] People know what you store (name, email, expenses) and how to ask you to delete it

## Growing beyond one server

1. **Database to RDS for PostgreSQL**, Multi-AZ, in private subnets. This matters most: it adds
   automatic backups, point-in-time recovery and failover. Point `POSTGRES_HOST` at it.
2. **Containers to ECS Fargate** behind an Application Load Balancer. Run `api` as a service with
   two or more tasks, `alembic upgrade head` as a one-off task before each release, and
   `python -m app.ops.reconcile` as a scheduled task. The API keeps nothing in memory between
   requests, so adding tasks needs no code change.
3. **Watch connections:** tasks × workers × 15 must stay below the database's limit. Beyond that,
   add RDS Proxy or PgBouncer.
4. **Secrets to AWS Secrets Manager**, and logs to CloudWatch. They are already JSON.
