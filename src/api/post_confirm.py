"""Cognito post-confirmation trigger: every new sign-up gets its own company (tenant).

custom:tenant_id is not writable by the app client, so a user can never move
themselves into another company; only this trigger (and admins) set it.
"""

from __future__ import annotations

import secrets

import boto3

from adms.store import Store

_cognito = None


def handler(event, context=None):
    if event.get("triggerSource") != "PostConfirmation_ConfirmSignUp":
        return event
    attrs = event["request"]["userAttributes"]
    if attrs.get("custom:tenant_id"):
        return event
    tenant = "t-" + secrets.token_hex(6)
    company = (attrs.get("custom:company") or attrs.get("email", "").split("@")[0])[:80]
    Store().put_tenant(tenant, company)
    global _cognito
    _cognito = _cognito or boto3.client("cognito-idp")
    _cognito.admin_update_user_attributes(
        UserPoolId=event["userPoolId"],
        Username=event["userName"],
        UserAttributes=[{"Name": "custom:tenant_id", "Value": tenant}],
    )
    return event
