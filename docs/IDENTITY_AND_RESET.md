# Phone verification, trial-repeat prevention and password reset

## Current state (verified in the build environment)
- Signup takes an Egyptian mobile number and a password. **The number is not verified.** Anyone can register someone else's number or many numbers.
- Therefore **repeat-trial prevention is NOT complete and must not be claimed.** What exists: deleting an account keeps a pseudonymous hash of the number with the trial/subscription dates, so delete-and-re-register with the same number does not restart the trial. A different number, or an unverified number, still gets a new trial. Per-IP signup rate limit (10/hour) is a speed bump only.
- Password change works with proof of the current password (rate limited, ends other sessions). **Admin-assisted password reset is built**: the admin issues a one-time 8-digit code (30 minutes, single use) and hands it to the student; the code is never sent by the app. **Automatic reset by message is not built**, because it needs a verified delivery channel.

## Delivery options researched (no signup, no spend; prices are third-party reports, confirm on the provider before use)
| Option | What it would give | Facts found | Open issues |
| --- | --- | --- | --- |
| WhatsApp Business Platform authentication message | One channel for number verification and reset codes; fits an Egyptian audience | Per delivered message, charged by category and recipient country. Third-party pages (OmniChannels, Telerivet, MessageFlow Pro) report Egypt authentication at about $0.0036 per message from 1 Oct 2026; official page: https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing | Paid; needs a Meta business setup and a sending number; template approval; per-message cost scales with signups |
| SMS OTP | Number verification and reset | Twilio: Egyptian operators block and filter messages, pre-registered alphanumeric sender IDs recommended (https://www.twilio.com/en-us/guidelines/eg/sms). Infobip: reselling is prohibited in Egypt, local sender IDs need a direct agreement (https://www.infobip.com/docs/essentials/mena-registration/egypt-letter-of-authorization-loa-guidelines) | Paid; registration friction; delivery reliability |
| Firebase phone auth | Hosted OTP | Phone verification is supported globally but not every network delivers reliably (https://firebase.google.com/docs/auth/faq-and-troubleshooting). Pricing for phone auth NOT verified | Pricing and plan requirements unverified; adds a Google dependency |
| Email at signup | Free-ish reset | Not researched in depth; does not verify the phone number, so it does not stop repeat trials | Needs an email sender and a new required field |
| Manual reset by an admin through the WhatsApp unlock contact | No new service | Unlock contact is set (default 201055370118) | Social-engineering risk, does not scale, does not verify the number |

No option is chosen. The owner decides the channel and whether paid per-message costs are acceptable.

## Deletion tombstone (UNRESOLVED privacy decision, do not deploy as-is)
Now: after self-deletion we keep a keyed (HMAC-SHA256, MSP_TOMBSTONE_SECRET) token of the phone number plus trial/subscription dates, so deleting and re-signing up does not reset the trial. The token is not reversible without the secret, but it is still a persistent identifier.
Open: retention length (e.g. purge once the trial window and any paid period have ended), whether to keep it at all, and what the user is told. The secret must be set in production and rotated only with a plan (rotation drops the match). Not decided by the owner.
