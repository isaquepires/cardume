# People from the company's directory (SCIM)

The directory where your company keeps its people's accounts (Microsoft Entra ID, Okta or another one that speaks SCIM 2.0) can bring them into your organization in Cardume, keep their name and email up to date, give them an access profile, and take them out when they leave the company.

The **Company directory (SCIM)** module comes with Cardume and starts turned off. How it works inside is in [ARCHITECTURE.md](ARCHITECTURE.md#company-directory).

It goes well with [sign-in with the company's account](SSO.md): the directory says who is in the organization, and the sign-in lets them in without a password. Each one also works alone.

> Cardume's service passes an independent SCIM 2.0 conformance checker ([scim2-tester](https://github.com/python-scim/scim2-tester)), except that a person's `active` cannot be removed, only changed. The steps below follow each directory's documentation and have not been tried against the real services yet. If something does not match, please [open an issue](https://github.com/isaquepires/cardume/issues).

## Before you start

- You need to be an admin of the organization in Cardume and to manage applications in the directory.
- Cardume must be reachable from the internet over HTTPS, because the directory calls it.
- Confirm your company's email domains in Cardume: turn on the **Company account sign-in** module and follow [step 1 of its guide](SSO.md#1-the-companys-domains). You do not need to set up the sign-in itself.
- See the list of who is in the organization with a company email: the directory will only take out the people it knows.

## 1. In Cardume

1. Turn on **Company directory (SCIM)** in **Settings → Modules**, then open **Set up the directory**.
2. **Create the key.** The page shows the service's address and the key. Copy the key now, because it is not shown again.

Nobody comes in or leaves until you turn it on in the directory.

## 2. In the directory

### Microsoft Entra ID

1. In the [Microsoft Entra admin center](https://entra.microsoft.com/), open **Enterprise apps → New application → Create your own application**, name it and choose to integrate an application you don't find in the gallery. An application registered only for sign-in with OpenID Connect may not offer provisioning; create this one beside it.
2. In the application, open **Provisioning** and start a new configuration.
3. In **Tenant URL**, paste the service's address with `?aadOptscim062020` at the end. That asks Entra ID to follow the SCIM standard more closely; Cardume also takes what it sends without it. In **Secret token**, paste the key. **Test the connection** and save.
4. Look at the attribute mappings for users. Cardume uses `userName`, `active`, `displayName`, `name.givenName`, `name.familyName`, `emails[type eq "work"].value` and `externalId`. The others can stay: they are ignored. For `externalId`, prefer `objectId`, which never changes for a person.
5. In **Users and groups**, assign who should be in Cardume, and keep the scope at the assigned users and groups.
6. Try one person with **Provision on demand**, then **Start provisioning**. Entra ID sends changes about every 40 minutes.

### Okta

1. Use the application your people sign in to Cardume with, or create one. Okta offers SCIM on SAML and SWA applications, and on OpenID Connect ones only in some versions of its wizard.
2. In the application's **General** tab, edit the **App Settings**, choose **SCIM** as the provisioning and save.
3. In the new **Provisioning** tab, under **Integration**, fill in:
   - **SCIM connector base URL:** the service's address;
   - **Unique identifier field for users:** `userName`;
   - **Supported provisioning actions:** Push New Users, Push Profile Updates and, if you want its groups, Push Groups. Import New Users and Profile Updates also works;
   - **Authentication Mode:** HTTP Header, with the key in **Authorization**.
4. Test and save. Then, under **To App**, turn on creating users, updating their attributes and deactivating them.
5. Assign people in **Assignments**, and choose the groups to send in **Push Groups**.

### Google Workspace

Google offers SCIM for applications of your own only as a beta, to a limited number of customers. If yours has it: in the SAML application, open **Autoprovisioning**, and give the service's address as the **Endpoint URL** and the key as the **Access token**. Otherwise, use [company sign-in](SSO.md), which works with Google Workspace, and remove who leaves by hand.

### Another directory

Any SCIM 2.0 client that authenticates with a Bearer token should work. What the service supports:

| | |
| --- | --- |
| Address | `https://<your Cardume>/o/<organization>/diretorio/scim/v2` |
| Authentication | `Authorization: Bearer <key>` |
| Resources | `/Users`, `/Groups`, `/ServiceProviderConfig`, `/ResourceTypes`, `/Schemas` |
| Changes | `POST`, `PUT`, `PATCH`, `DELETE` |
| Filters | `eq`, joined by `and`, on `userName`, `externalId`, `id`, `emails.value` and `active` for people, and `displayName`, `externalId`, `id` and `members.value` for groups |
| Pages | `startIndex` and `count`: 100 by default, up to 200 |
| Limits | 1,500 requests a minute, then `429` with `Retry-After` |
| Left out | bulk requests, sorting, ETags, `/Me`, `/.search` and changing passwords |

## 3. Access profiles

- **The profile of who comes in** is on Cardume's page, and counts for people who come in from then on. A pending invitation for the person wins over it.
- **Groups:** after the directory sends its groups, they show up on the same page, and you can give a profile to each. The people in it get that profile right away, and whoever joins the group later gets it too. With more than one group, the profile that allows the most counts. Leaving the group goes back to the profile of who comes in.
- **Admins:** the directory never makes anyone an admin, nor changes the profile of one. Choose admins on the **People** page.

## What to know

- **Only the company's people:** the directory sees and changes only people whose email is in a domain you confirmed. Guests and clients with other emails stay as they are, and you still invite them on the **People** page.
- **Whoever was already in the organization** is linked to the directory's record of the same email, and keeps the profile they have. The page lists the people with a company email whom the directory has not linked yet: check whether they still work there.
- **Disabling, unassigning or deleting someone in the directory** takes them out of the organization the next time it sends its changes, with the same effect as removing them on the **People** page. Their account is not deleted, since it may be in other organizations, and what they did stays on the cards. They do not come back on their own through company sign-in: enable them in the directory again, or send them an invitation.
- **The last admin** cannot be taken out: the directory gets an error, which shows in its log, until there is another admin.
- **Nobody gets an email** when the directory brings them in. Tell your people where to sign in.
- **Someone who already had an account** in Cardume with the company's email keeps it, with its password. An account whose email was never confirmed loses its password and API keys first, because someone else could have opened it with that address.
- **Names and emails** follow the directory, except a name the person changed in Cardume and an account the person moved to an email of their own.
- **The installation's staff** (accounts with access to `/admin/`) keep their name and email, and must have confirmed their email for the directory to bring them in.
- **Keep the key safe:** whoever has it can add and remove people. It is stored only as a hash. If it leaks, **create another key**: the old one stops at once, until you paste the new one in the directory.
- **Turning it off** (**Disconnect the directory**) forgets the key, the groups and what the directory said about each person. The people stay, with the profiles they have.
- **The audit log** records who came in and left, the profiles and emails that changed, and each change of the key.
