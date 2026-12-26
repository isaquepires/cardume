# WhatsApp

Your company's WhatsApp number can work together with Cardume: each new conversation becomes a card, with the person as a contact, and the team reads and answers from the card's page.

The **WhatsApp** module comes with Cardume and starts turned off. It uses Meta's official platform (WhatsApp Business Platform, Cloud API), straight from your company's own app there, with no company in between. How it works inside is in [ARCHITECTURE.md](ARCHITECTURE.md#whatsapp).

> The steps below follow Meta's documentation. The module was tried against a stand-in for Meta's service, not with a real number yet. Try it with Meta's test number before moving your company's own, and if something does not match, please [open an issue](https://github.com/isaquepires/cardume/issues).

## Before you start

- **It costs money.** Meta charges your company for the messages, by kind and country, and gives a number of free answers a month. See [its prices](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing).
- **The number moves.** A number on this platform is not used in the regular WhatsApp or WhatsApp Business app at the same time. Meta gives a free test number to begin with, which only writes to the few people you list.
- Cardume must be reachable from the internet over HTTPS, because Meta calls it, and `ENDERECO_DO_SITE` must have its address.
- The worker (`python manage.py trabalhador`) must be running: it brings the photos and documents people send.
- You need to be an admin of the organization in Cardume, and to manage your company's business portfolio at Meta.

## 1. At Meta: the app and the number

1. In [Meta for Developers](https://developers.facebook.com/apps/), create an app with the use case **Connect with customers through WhatsApp**, in your company's business portfolio.
2. In the app, under **WhatsApp → API Setup**, add your number, or stay with the test number for now. Copy the **Phone number ID** and the **WhatsApp Business Account ID**. They are long numbers, not the phone number.
3. In **App settings → Basic**, copy the **App secret**.
4. In the [business settings](https://business.facebook.com/settings/), under **System users**, create one, give it the app and the WhatsApp account, and generate a token for the app with the permissions `business_management`, `whatsapp_business_management` and `whatsapp_business_messaging`. Choose how long it lasts with care: when it expires, messages stop going out until you put another one in Cardume. The token on the API Setup page only lasts a few hours, and is good just for a try.

## 2. In Cardume: connect

1. Turn on **WhatsApp** in **Settings → Modules**. It turns on the service inbox, contacts and files too.
2. Open **Set up WhatsApp**, fill in the two IDs, the token and the app secret, and choose **Test and connect**. Cardume reads the number from Meta, asks to be told about its messages and brings the list of approved templates.
3. Under **New conversations**, choose the column where they become cards and who leads them. Left empty, they follow the service inbox. While neither has a column, conversations wait, and become cards when you choose one.

## 3. At Meta: tell it where Cardume is

1. In the app, under **WhatsApp → Configuration**, paste the **Callback URL** and the **Verify token** that Cardume's page shows, and save. Meta calls the address right away to check it.
2. In the webhook fields, subscribe to **messages**. Cardume uses no other.
3. Publish the app (**Live** mode). Without it, Meta only sends test notices.

Now write to the number from another phone. The card should show up in a moment, and Cardume's page shows when Meta last called.

## Writing to people

- **Within 24 hours** of the person's last message, the team writes freely from the card's WhatsApp page.
- **After that, or to start a conversation**, WhatsApp only accepts a **template** approved by Meta. Create them in [WhatsApp Manager](https://business.facebook.com/wa/manage/message-templates/). Cardume brings the approved ones twice a day, or when you choose **Refresh the list**. It sends those made of text, with fields in the body. The ones with an image or a field at the top, a button with a field, or a code are left out, and the page says how many.
- Only write to people who agreed to hear from you: Meta demands it, and blocks numbers people complain about.

## What to know

- **Which card a message goes to:** the card of the message it answers, when the person quotes one; otherwise the card where the conversation is happening, while it is active or if the last message is less than a day old; otherwise, a new card. Writing to someone from another card brings the conversation there.
- **Contacts** are found by phone number, however it was typed, with or without the Brazilian ninth digit. Write down the country code for numbers from abroad (`+351 ...`); without it, the number is taken as from the country in the settings. Someone nobody knows becomes a new contact.
- **Photos, audios, videos and documents** people send go into the card's files, within the storage quota. WhatsApp keeps them for seven days, and Cardume keeps trying until then. The team cannot send files from Cardume yet, only text.
- **Who sees:** whoever sees the card and has the permission **See the WhatsApp conversations**. Writing takes **Write on WhatsApp from the cards**. Only admins set it up.
- **Delivery:** each message shows whether it was sent, delivered or read, and whoever sent one that did not arrive is told by email, if they want.
- **Personal data (LGPD, GDPR):** a contact's export includes their WhatsApp messages. Deleting the contact erases their number and the link to them; the messages stay on the cards, like comments. Meta also handles these conversations, on its own terms.
- **Disconnecting** keeps the messages on the cards. Remove the callback address at Meta too.

## When something goes wrong

- **"Meta refused the access token":** it expired or was revoked. Make another one (step 1.4) and put it under **Change the connection**.
- **"A signature that does not match":** the app secret in Cardume is not from the app where the callback address was registered.
- **Messages go out but none arrive:** look at **Last call from Meta** on Cardume's page. If there is none, check the callback address, the **messages** field and whether the app is live.
- **"Meta's test number only writes to those on its list":** add the person's number to the list, in **API Setup**.
