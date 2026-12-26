# Sign-in with the company's account

People sign in to an organization with the account they already have at their company, in Google Workspace, Microsoft Entra ID or any other provider that speaks OpenID Connect or SAML 2.0 (Keycloak, Okta, Authentik, AD FS...), without another password.

The **Company account sign-in** module comes with Cardume and starts turned off. How it works inside is in [ARCHITECTURE.md](ARCHITECTURE.md#company-sign-in).

## Before you start

- You need to be an admin of the organization in Cardume, and to be able to create an application in your provider and a record in your domain's DNS.
- Cardume must be reachable over HTTPS: Google and Microsoft refuse other return addresses, except `localhost`.
- If your organization has its own domain in Cardume, the setup page lists two return addresses. Register both.

Turn the module on in **Settings → Modules**, then follow **Set up the sign-in**. The page has four steps.

## 1. The company's domains

Only people with an email in a **confirmed** domain can come in this way. Without the proof, an organization could set up a provider of its own that claims to be anyone, and enter other people's accounts.

1. Add the domain that comes after the `@` in the company's emails. Subdomains count apart: `company.com` does not cover `branch.company.com`.
2. In the domain's DNS, create the TXT record the page shows: the name `_cardume.company.com` and the value `cardume=...`.
3. **Check**. A new record can take from a few minutes to a day to show up.

Keep the record: if another organization proves the same domain and yours is gone from the DNS, the domain goes to them. Whoever runs the installation can also confirm a domain in the admin (`/admin/`), for one that is not in the public DNS.

## 2. The provider

Choose where the company's accounts are, and register the return address (or addresses) the page shows in the application you create there.

### Google Workspace

1. In the [Google Cloud console](https://console.cloud.google.com/), choose or create a project of the company's and open **Google Auth Platform**. The first time, fill in the application's name and choose the **Internal** audience, so only accounts of your Workspace can use it.
2. In **Clients**, create a client of the **Web application** type and add the return address to the **Authorized redirect URIs**.
3. Copy the **client ID** and the **client secret** to Cardume. Google shows the secret only when it is created. A new client can take a few minutes to work.

Cardume accepts only accounts that Google says belong to the Workspace of a confirmed domain. A personal Google account opened with a company address does not get in.

### Microsoft Entra ID

1. In the [Microsoft Entra admin center](https://entra.microsoft.com/), open **App registrations → New registration**. Choose **Single tenant only** (accounts in this organization's directory) and add the return address as a redirect URI of the **Web** platform.
2. On the application's overview, copy the **Application (client) ID** and the **Directory (tenant) ID** to Cardume.
3. In **Certificates & secrets**, create a client secret and copy its **Value**, not its ID. Write down when it expires: people stop coming in on that day, until an admin saves a new one in Cardume.
4. Recommended: in **Token configuration**, add the optional claim `email` to the **ID** token. Without it, Cardume uses the person's sign-in name (`preferred_username`), which works when it is the same as their email.

### Another provider (OpenID Connect)

Prefer this one to SAML when your provider offers both: there is less to set up, and the provider's keys renew on their own.

Create a **confidential client** with the **authorization code** flow, and copy its ID and secret to Cardume. The provider's address is its *issuer*, such as `https://login.company.com` or, in Keycloak, `https://login.company.com/realms/company`. Cardume reads the rest from `<issuer>/.well-known/openid-configuration`.

The provider needs to:

- sign the ID tokens with an asymmetric key (RS256, ES256 and the like) published in its `jwks_uri`;
- send the `email` claim, in the ID token or in the userinfo endpoint. When it sends `email_verified: false`, the person is refused;
- have a public HTTPS address. For a provider on the internal network, whoever runs the installation sets `SSO_REDE_INTERNA=True`.

### Another provider (SAML 2.0)

For providers that only offer SAML applications, such as older versions of AD FS.

1. In your provider, create a SAML 2.0 application. Register the **identifier (Entity ID)** and the **return address** (also called ACS or Reply URL) that Cardume's page shows, or give the provider the address of Cardume's metadata, linked on the same page.
2. Set what the provider sends:
   - a **NameID** that never changes for a person, with the *persistent* format if you can choose (in Entra ID, `user.objectid`). An email works too, but a person whose email changes becomes someone new to Cardume. The *transient* format is refused;
   - an **email** attribute, named `email`, `mail` or as Microsoft's and LDAP's claims. Without it, Cardume uses the NameID when it is an email;
   - optionally, the name: `displayName`, or `firstName` and `lastName`.
3. In Cardume, give the **address of the provider's metadata** (in AD FS, `https://<server>/FederationMetadata/2007-06/FederationMetadata.xml`), or paste the XML. Prefer the address: when the provider changes its certificate, Cardume reads the new one from there on its own. With a pasted XML, people stop coming in until an admin pastes the new one.

The provider needs to accept requests by HTTP-Redirect and answer by HTTP-POST, and to sign the assertion or the whole response with SHA-256 or better. Cardume does not sign its requests, does not take encrypted assertions (the connection is already HTTPS) and has no single logout.

Opening Cardume from the provider's own panel works: Cardume does not trust a response it did not ask for, so it sends the person back to the provider with a request, usually without them noticing.

## 3. The test

**Test the sign-in** goes to the provider and back without changing your session, and shows who the provider recognized or what went wrong, with the provider's own message. The sign-in can only be turned on after a test that worked.

## 4. Who comes in

- **Let people sign in with the company's account** turns it on. A button appears on the sign-in page, and the setup page shows a direct address to put on the company's intranet or app panel.
- **Without an invitation:** when on, whoever signs in joins the organization with the profile you choose, never as an admin. When off, only current members and people with a pending invitation come in.
- **Require the company's account:** members with an email in a confirmed domain only see the organization after coming in through the provider, and again every 12 hours, usually without typing anything. Admins can still use their password, so a problem at the provider does not lock everyone out, and so can people with emails of other domains (guests, clients). API keys keep working: revoke them on the organization's keys page.

## What to know

- **Accounts are matched by email** the first time, and by the provider's own identifier from then on, so someone whose email changes at the company keeps their Cardume account.
- **An address that passes to another person** is refused while the first person is still in the organization, so nobody inherits a colleague's account by surprise. After you remove the first person, the second one can come in, and takes over the Cardume account that has the address. To give them a new account instead, have the first person's email changed, or their account deleted, before that.
- **When someone leaves the company,** disabling them at the provider stops them from coming in through it. With the requirement on, they lose the organization within 24 hours. Without it, a password they have in Cardume and a session already open keep working: remove them from the organization too, or let the company's directory do it on its own ([SCIM.md](SCIM.md)).
- **An account whose email was never confirmed** loses its password, its API keys and its calendar address when its owner first comes in through the company, because someone else could have opened it with their address. The person can set a new one with "Forgot your password?".
- **The installation's staff** (accounts with access to `/admin/`) never come in this way: they reach every organization, so no single organization's provider may open their account.
- **The audit log** records changes to the domains, the provider and the options, and the people who join.
