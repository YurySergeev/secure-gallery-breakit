# Data-Flow Diagrams

[Back to README](../README.md)


**Legend:** rectangles are external entities, rounded boxes are processes, cylinders are data stores, arrows are data flows, and red dashed borders are trust boundaries.

## Trust boundaries

| Boundary | Between | What is checked |
| --- | --- | --- |
| Trust boundary 1 | Browser and app (web container) | Login session, role, CSRF token and input on every request |
| Trust boundary 2 | App and database (db container) | The app connects only as the limited `gallery_app` account, with parameterized queries |

## Level 0: the whole app

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 320, "nodeSpacing": 30}}}%%
flowchart LR
    guest["Guest<br/>(browser)"]
    employee["Employee<br/>(browser)"]
    admin["Admin<br/>(browser)"]

    subgraph tb1 ["Trust boundary 1 · app (web container)"]
        app("Secure Gallery app (Flask)<br/>1.0 Log in and out<br/>2.0 Record gallery events<br/>3.0 View occupancy and history<br/>4.0 Manage users, rooms, audit log")
        subgraph tb2 ["Trust boundary 2 · database (db container)"]
            d1[("D1 Accounts<br/>users, session hashes")]
            d2[("D2 Gallery data<br/>persons, rooms, state, events")]
            d3[("D3 Audit log<br/>append-only for the app")]
        end
    end

    guest <-->|"F1: credentials,<br/>history requests<br/> HTML pages"| app
    employee <-->|"F1: credentials,<br/>event forms, searches<br/> HTML pages"| app
    admin <-->|"F1: credentials,<br/>user and room changes<br/> HTML pages"| app
    app <-->|"F2: SQL queries<br/> user rows,<br/>session hashes"| d1
    app <-->|"F2: SQL queries<br/> person, room,<br/>event rows"| d2
    app <-->|"F3: audit records<br/>(insert only)<br/> audit rows (admin view)"| d3

    style tb1 fill:transparent,stroke:#d9534f,stroke-width:2px,stroke-dasharray:6 4
    style tb2 fill:transparent,stroke:#d9534f,stroke-width:2px,stroke-dasharray:6 4
```

- **F1** - everything between a browser and the app: credentials, the session cookie, forms with their CSRF token, and HTML pages back.
- **F2** - parameterized SQL queries and the rows they return.
- **F3** - audit records. The app can add them and show them to admins, but can't change or delete them.

## Level 1: log in - 1

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 320, "nodeSpacing": 30}}}%%
flowchart TB
    user["User<br/>(browser)"]

    subgraph tb1 [" "]
        tb1label["Trust boundary 1"]
        p11("1.1 Check rate limit<br/>and CSRF token")
        p12("1.2 Look up user")
        p13("1.3 Check lockout")
        p14("1.4 Verify Argon2id hash")
        p15("1.5 Count failure,<br/>lock after 5")
        p16("1.6 Create session,<br/>set sid cookie")
        p17("1.7 Write audit record,<br/>send response")
        subgraph tb2 [" "]
            tb2label["Trust boundary 2"]
            d1[("D1 Accounts<br/>users, sessions")]
            d3[("D3 Audit log")]
        end
    end

    reply["User<br/>(browser)"]

    user -->|"username, password,<br/>CSRF token"| p11
    p11 -->|"username, password"| p12
    p12 <-->|"username ⇄ user row"| d1
    p12 -->|"user row or dummy hash"| p13
    p13 -->|"user row, password"| p14
    p14 -->|"failed attempt"| p15
    p14 -->|"verified user"| p16
    p15 -->|"failure count, lock time"| d1
    p16 -->|"session token hash"| d1
    p11 -->|"rejected request"| p17
    p13 -->|"locked account"| p17
    p15 -->|"failed login"| p17
    p16 -->|"new session"| p17
    p17 -->|"audit record"| d3
    p17 -->|"generic error, or<br/>sid cookie + redirect"| reply
    user ~~~ tb1label
    p17 ~~~ tb2label

    style tb1 fill:transparent,stroke:#d9534f,stroke-width:2px,stroke-dasharray:6 4
    style tb2 fill:transparent,stroke:#d9534f,stroke-width:2px,stroke-dasharray:6 4
    classDef boundary fill:transparent,stroke:transparent,color:#d9534f,font-weight:bold
    class tb1label,tb2label boundary
```



## Level 1: record an event - 2

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 320, "nodeSpacing": 30}}}%%
flowchart TB
    staff["Employee or Admin<br/>(browser)"]

    subgraph tb1 [" "]
        tb1label["Trust boundary 1"]
        p21("2.1 Check CSRF token,<br/>resolve session")
        p22("2.2 Check role:<br/>employee or admin")
        p23("2.3 Validate input<br/>(allow-list)")
        p24("2.4 Lock the person's state row,<br/>check the transition<br/>(stops T4 and double-submit races)")
        p25("2.5 Save event,<br/>update person state")
        p26("2.6 Write audit record,<br/>send response")
        subgraph tb2 [" "]
            tb2label["Trust boundary 2"]
            d1[("D1 Accounts")]
            d2[("D2 Gallery data")]
            d3[("D3 Audit log")]
        end
    end

    reply["Employee or Admin<br/>(browser)"]

    staff -->|"event form, CSRF token,<br/>session cookie"| p21
    p21 <-->|"session lookup ⇄ user, role"| d1
    p21 -->|"user, role, form data"| p22
    p22 -->|"form data"| p23
    p23 -->|"person ID, event type, room ID"| p24
    p24 <-->|"row lock ⇄ current state"| d2
    p24 -->|"legal transition"| p25
    p25 -->|"new event, new state"| d2
    p21 -->|"no valid session"| p26
    p22 -->|"denied request"| p26
    p23 -->|"invalid input"| p26
    p24 -->|"illegal transition"| p26
    p25 -->|"recorded event"| p26
    p26 -->|"audit record"| d3
    p26 -->|"result or error page"| reply
    p26 ~~~ d1
    p26 ~~~ d2
    staff ~~~ tb1label
    p26 ~~~ tb2label

    style tb1 fill:transparent,stroke:#d9534f,stroke-width:2px,stroke-dasharray:6 4
    style tb2 fill:transparent,stroke:#d9534f,stroke-width:2px,stroke-dasharray:6 4
    classDef boundary fill:transparent,stroke:transparent,color:#d9534f,font-weight:bold
    class tb1label,tb2label boundary
```


