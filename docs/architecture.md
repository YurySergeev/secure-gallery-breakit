# Architecture

[Back to README](../README.md)

The app runs as two Docker containers on one host: `web` (Flask) and `db` (PostgreSQL). Every request crosses two trust boundaries before it reaches the data.

```mermaid
graph TB
    browser["Web browser<br/>Guest · Employee · Admin"]

    subgraph tb1 ["Trust boundary 1 · Docker host (your PC)"]
        env[".env file<br/>secrets injected at start<br/>not in the image, not in Git"]
        subgraph net ["Compose network (private)"]
            subgraph web ["web container · Gunicorn · non-root user"]
                ui["Web application<br/>Jinja2 pages and forms"]
                api["Backend<br/>Flask 3 routes:<br/>auth · admin · gallery"]
            end
            subgraph tb2 ["Trust boundary 2 · database"]
                db[("db container<br/>PostgreSQL 16<br/>port 5432, no host port")]
            end
        end
        vol[("pgdata volume<br/>database files")]
    end

    browser -->|"HTTP :8000<br/>published on 127.0.0.1 only"| ui
    ui -->|requests| api
    api -->|"SQL :5432<br/>as gallery_app<br/>(limited rights)"| db
    db -->|stores data| vol
    env -.->|secrets| api
    env -.->|secrets| db

    style tb1 fill:transparent,stroke:#d9534f,stroke-width:2px,stroke-dasharray:6 4
    style tb2 fill:transparent,stroke:#d9534f,stroke-width:2px,stroke-dasharray:6 4
    
```


