# Secure Gallery: setup for the Break It team

Two ways to start the app:

* **Part 1: a clean, fresh app.** An empty gallery (four rooms, no people) with just your admin account.
* **Part 2: a populated app.** The same, plus demo data: 40 people, two weeks of visits, several people in every room right now, a full audit log and demo accounts for every role.

Part 2 is Part 1 plus one step. Run every command from the repository folder, in PowerShell or Git Bash.

**You need:** Docker Desktop (Windows 10/11 or macOS) or Docker Engine with Compose (Linux), Git, and a web browser.

## Part 1: Clean, fresh app

**1. Get the code**

```
git clone https://github.com/YurySergeev/secure-gallery-breakit.git
cd YOUR/INSTALL/PATH/secure-gallery-breakit
```

**2. Make sure Docker is running**

```
docker info
```

If this prints an error, start Docker Desktop App and wait until it shows "Engine running".

**3. If you have run the app before, or have other docker projects wipe it** (skip this on a first install)

```
docker compose down -v
```

This deletes the old database, accounts and all.

**4. Set up and start the app**

On **Windows**, one command creates `.env` with random secrets, builds and starts the app, and runs the tests:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

`-ExecutionPolicy Bypass` only lets this one script run; Windows may block it otherwise. It takes a few minutes, and every line of the summary at the end should start with `[OK  ]`.

On **macOS or Linux** (or Windows without the script) Manually inpput values:

```
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Run the `python` line three times and paste the three values after `POSTGRES_PASSWORD=`, `APP_DB_PASSWORD=` and `SECRET_KEY=` in `.env`. Then:

```
docker compose up --build -d
```

**5. Check that it's running**

```
curl http://127.0.0.1:8000/health-flag
```

It should print `ok`. If not, wait a few seconds and try again.

**6. Create your admin account**

```
docker compose exec web flask create-admin
```

Type a username (3 to 32 letters, digits, `.`, `_` or `-`), then a password (12 to 128 characters) twice. The password isn't shown as you type. There are no default accounts; this creates the "super Admin"

**7. Log in**

Open **http://127.0.0.1:8000** and log in with that account. You have a clean app: four empty rooms and your admin. As the admin you can add people, accounts and rooms on the People, Users and Rooms pages.

## Part 2: Populated app

**1. Do Part 1, steps 1 to 6**

The demo data only loads into a fresh app with no people yet, so don't skip step 3 if you have used the app before.

**2. Load the demo data**

```
docker compose cp for-breakIt-team/demo_data.py web:/tmp/demo_data.py
docker compose exec web python /tmp/demo_data.py
```

It asks for one password to give all the demo accounts (12 to 128 characters, typed twice). Or press Enter to get a random one: it is printed at the end, once, so copy it. Loading takes about 10 seconds.

**3. Log in**

Open **http://127.0.0.1:8000** and log in with your own admin, or with any demo account and the password from step 2:

| Username | Role | State |
| --- | --- | --- |
| `admin.demo` | admin | |
| `staff.ana` | employee | In the gallery now |
| `staff.ben` | employee | Outside |
| `guest.olivia` | guest | In a room now, has past visits |
| `guest.liam` | guest | In the gallery, not in a room |
| `guest.noah` | guest | Outside, has past visits |
| `guest.emma` | guest | Has never visited |
| `old.staff` | employee | Deactivated: can't log in |
| `locked.guest` | guest | Locked for 15 minutes after 5 failed logins |

You now have a populated app: 6 rooms with 2 to 5 people in each (and 3 more in the gallery outside any room), 40 people, about 750 events over the last two weeks (the history search has many pages) and about 850 audit log entries.

## Starting over

To go back to a clean app, or to reload the demo data from scratch:

```
docker compose down -v
docker compose up --build -d
```


## More

* **Every route**, with its inputs and status codes: [docs/api.md](../docs/api.md)
* **Running the tests** (`docker compose --profile test run --rm tests`, expected `249 passed`) and other checks: [docs/testing.md](../docs/testing.md)
* **Scripting requests:** in Git Bash, `source for-breakIt-team/session.sh` loads `curl` helpers that handle the login cookie and CSRF token, e.g. `sg_login staff.ana 'password'`, `sg_get /occupancy`, `sg_post /admin/rooms name=Textiles`. Run `sg_help` for the full list.
* **Database shell:** `docker compose exec db psql -U postgres -d gallery`
* **App log:** `docker compose logs -f web`
