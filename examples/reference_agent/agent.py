"""Reference agent: answers "summarize yesterday's signups" without ever seeing a credential.

Every run goes through AgentSession: policy decision -> audit -> mint -> audit
-> execute -> audit. The chain file (chain.jsonl) is offline-verifiable with
`keyward-verify`. The tmp_* username is printed (audit-safe); the password
exists only inside the broker/provider hop.

Run:  uv run python examples/reference_agent/agent.py
      uv run python examples/reference_agent/agent.py --target prod-rw   # audited deny
      uv run python examples/reference_agent/agent.py --loop 10          # break-glass demo
"""

import argparse
import sys
import time
import uuid
from pathlib import Path

from keyward.akeyless_sdk import SdkAkeylessClient, gateway_api_host
from keyward.audit import AuditChain
from keyward.auth import ApiKeyAuthProvider, UniversalIdentityAuthProvider
from keyward.auth.base import AuthProvider
from keyward.broker import CredentialBroker
from keyward.config import AuthType, KeywardSettings, load_settings
from keyward.errors import ConfigError, KeywardError, PolicyDeniedError
from keyward.policy import PolicyEngine
from keyward.providers.postgres import PostgresProvider
from keyward.session import AgentSession

SIGNUP_SUMMARY_SQL = """
select count(*) as signups,
       count(*) filter (where plan = 'pro') as pro_signups
from signups
where created_at >= date_trunc('day', now() - interval '1 day')
  and created_at <  date_trunc('day', now())
"""


def build_auth(settings: KeywardSettings, client: SdkAkeylessClient) -> AuthProvider:
    if settings.auth_type is AuthType.API_KEY:
        if settings.access_key is None:
            raise ConfigError("auth_type=api_key requires KEYWARD_ACCESS_KEY")
        return ApiKeyAuthProvider(client, settings.access_id, settings.access_key)
    if settings.uid_token is None:
        raise ConfigError("auth_type=universal_identity requires KEYWARD_UID_TOKEN")
    return UniversalIdentityAuthProvider(client, settings.access_id, settings.uid_token)


def main() -> int:
    parser = argparse.ArgumentParser(description="Keyward reference agent")
    parser.add_argument("--target", default="analytics-ro")
    parser.add_argument("--secret-path", default="/keyward/pg-readonly")
    parser.add_argument("--db-host", default="localhost")
    parser.add_argument("--db-port", type=int, default=5432)
    parser.add_argument("--db-name", default="keyward")
    parser.add_argument("--policy", type=Path, default=Path("examples/reference_agent/policy.yaml"))
    parser.add_argument("--chain", type=Path, default=Path("chain.jsonl"))
    parser.add_argument("--justification", default=None)
    parser.add_argument(
        "--loop",
        type=int,
        default=0,
        metavar="SECONDS",
        help="re-run the query every N seconds (for the break-glass demo)",
    )
    args = parser.parse_args()

    settings = load_settings()
    if settings.gateway_url is None:
        raise ConfigError("KEYWARD_GATEWAY_URL is required for dynamic secrets")

    client = SdkAkeylessClient(gateway_api_host(settings.gateway_url))
    auth = build_auth(settings, client)
    session_id = f"refagent-{uuid.uuid4().hex[:8]}"
    session = AgentSession(
        session_id=session_id,
        auth=auth,
        broker=CredentialBroker(client=client, auth=auth, targets={args.target: args.secret_path}),
        policy=PolicyEngine.from_yaml(args.policy),
        chain=AuditChain.open(
            path=args.chain, session_id=session_id, identity=auth.identity_descriptor()
        ),
        providers={
            args.target: PostgresProvider(host=args.db_host, dbname=args.db_name, port=args.db_port)
        },
    )

    print(f"identity : {auth.identity_descriptor()}")
    print(f"session  : {session_id}")
    print(f"chain    : {args.chain}")

    while True:
        try:
            result = session.run(
                args.target,
                "query",
                {"sql": SIGNUP_SUMMARY_SQL},
                justification=args.justification,
            )
        except PolicyDeniedError as exc:
            print(f"DENIED (audited): {exc}", file=sys.stderr)
            return 3
        if not result.success:
            print(f"query failed: {result.error}", file=sys.stderr)
            return 1
        for row in result.data:
            print(f"answer   : {row['signups']} signups yesterday, {row['pro_signups']} on pro")
        if not args.loop:
            return 0
        time.sleep(args.loop)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeywardError as exc:
        print(f"FAILED CLOSED: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
