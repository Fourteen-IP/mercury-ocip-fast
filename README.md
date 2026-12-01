[![Downloads](https://static.pepy.tech/badge/mercury-ocip-fast)](https://pepy.tech/project/mercury-ocip-fast)
[![Downloads/month](https://static.pepy.tech/badge/mercury-ocip-fast/month)](https://pepy.tech/project/mercury-ocip-fast)
[![Downloads/week](https://static.pepy.tech/badge/mercury-ocip-fast/week)](https://pepy.tech/project/mercury-ocip-fast)
[![PyPI version](https://img.shields.io/pypi/v/mercury-ocip-fast.svg)](https://pypi.org/project/mercury-ocip-fast/)

# mercury-ocip-fast

An async Python 3.12+ client for BroadWorks OCI-P. [Read the Docs](https://mercury-fast-docs.14ip.net)

There are two clients depending on how you connect.

`Client` holds a single set of credentials and manages a pool of authenticated sessions. When you pass a list of commands to `Client.command()`, it groups them into 15-command OCI envelopes (Per OCIP Spec) and runs those batches concurrently across the pool.

`SessionClient` is for multi-tenant SOAP workloads, it holds no credentials or pool, lets you export a session's `JSESSIONID` and OCI `sessionId` as a `SessionPair` object, and lets you resume that session later without logging in again.

Both TCP (`TCPSessionAtom`) and SOAP (`SOAPSessionAtom`) transports are supported.

Commands and responses are typed dataclasses generated from the BroadWorks XML schemas, so `client.command(UserGetRequest24(...))` returns `UserGetResponse24 | ErrorResponse` without needing to pass a response class.

## Install

```bash
uv add mercury-ocip-fast
# or
pip install mercury-ocip-fast
```

## Quick start

### TCP

```python
from mercury_ocip_fast import (
    Client,
    SessionPoolSettings,
    TCPSessionAtom,
    TCPSessionSettings,
)
from mercury_ocip_fast.commands.commands import UserGetRequest24

async with Client(
    host="broadworks.server",
    port=2209,
    username="admin",
    password="secret",
    atom_type=TCPSessionAtom,
    session_config=TCPSessionSettings(),
    pool_config=SessionPoolSettings(max_size=5),
) as client:
    # Single request
    response = await client.command(
        UserGetRequest24(user_id="user@example.com")
    )

    # Bulk requests are split into 15-command batches and run concurrently across the pool
    users = ["user1@example.com", "user2@example.com", "user3@example.com"]
    responses = await client.command(
        [UserGetRequest24(user_id=u) for u in users]
    )
```

TLS is enabled by default (`tls=True`) and uses plain-text login over the encrypted link. For self-signed certificates, keep TLS on and pass `verify=False`. To connect over plain TCP without TLS (typically port 2208), pass `tls=False` and the client switches to the challenge-response encrypted login.

### SOAP

```python
from mercury_ocip_fast import (
    Client,
    SOAPSessionAtom,
    SOAPSessionSettings,
    SessionPoolSettings,
)
from mercury_ocip_fast.commands.commands import UserGetRequest24

async with Client(
    host="https://broadworks.server/webservice/services/ProvisioningService",
    username="admin",
    password="secret",
    atom_type=SOAPSessionAtom,
    session_config=SOAPSessionSettings(),
    pool_config=SessionPoolSettings(max_size=5),
    verify=False,  # for self-signed certificates
) as client:
    response = await client.command(
        UserGetRequest24(user_id="user@example.com")
    )
```

For SOAP, `host` is the full service URL (`port` is optional and overrides the port in the URL if set). Use `tls=False` if connecting to an `http://` endpoint.

## Scope

This is intended as a backend library, not a general scripting or automation tool. If you want something for scripts and day-to-day automation, use [mercury-ocip](https://github.com/Fourteen-IP/mercury-ocip).

Be careful with pool sizes in production, pooled TCP can send a lot of commands in a short window, it is possible to overload a BroadWorks cluster depending on its hardware and network capacity.

## Legal notice

Mercury is an independent, open-source project and is not affiliated with, endorsed by, or supported by Cisco Systems, Inc.

BroadWorks is a product and trademark of Cisco Systems, Inc. Mercury provides a client interface to interact with BroadWorks systems via the Open Client Interface Protocol (OCI-P).

Mercury does not bypass, circumvent, or provide any additional permissions or licenses. To use Mercury, you must:

- Have an active, licensed BroadWorks system from Cisco
- Possess valid credentials and appropriate access permissions
- Comply with all Cisco licensing terms and agreements

The OCI-P commands in Mercury are generated from XML schemas:

> Copyright © 2018 BroadSoft Inc. (now part of Cisco Systems, Inc.) All rights reserved.

Mercury implements these publicly documented interfaces and does not include any proprietary Cisco code or intellectual property. All command structures follow the official OCI-P specification.
