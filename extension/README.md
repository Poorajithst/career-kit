<p align="center">
  <img src="assets/readme-hero.png" width="480" alt="PURA">
</p>

# PURA for career-kit

A Chrome extension that fills job applications on Ashby, Greenhouse, Lever, Workday and iCIMS.
This copy is a fork of [Mira](https://github.com/hyunwoo312/mira) by Hyunwoo Kim (MIT licence),
changed to work with the career-kit tracker. Upstream Mira's own features (profile presets,
answer bank, on-device ML field classifier) are still here.

## What this copy adds

- **Fills from tracker packets.** With a token saved, PURA asks the local tracker
  (`http://127.0.0.1:5057`) for the packet that matches the page and fills from it. When no
  packet matches, nothing is filled. If the packet was saved with the job page and the form lives at
  another address on the same site, the side panel offers that packet to pick; a picked packet is
  filled but never auto-submitted.
- **Fill report.** After each fill, PURA tells the tracker what it filled and what it left for
  you, and lists the unfilled fields in the side panel. Fields it filled from its on-device
  classifier's guess are listed under "Check these guesses". A field labelled "middle" is never
  filled with a full, first or last name.
- **Scoped token.** PURA uses its own token from `me/.autofill_token`. It works only on the
  autofill endpoints, not on the rest of the tracker's API.
- **Submit-log button.** After you submit an application, "I submitted this" logs it in the
  tracker with the exact resume that was attached.

The tracker and the extension agree on `autofill-contract.md` in this folder.

## Auto-submit (off by default)

PURA can press Submit for you, but only on packets you approved, and only while you watch.

- **Turning it on.** Run `/setup automation` in the kit. It sets whether auto-submit is on, your
  daily cap (1 to 10, default 5) and the name of the password manager that fills your logins. It
  is off until you turn it on.
- **Approving.** You approve each packet yourself on the tracker's **Approvals** page. Claude does
  not approve; only you do, on the Approvals page. Rebuilding a packet takes its approval away.
- **Which forms.** Only Greenhouse, Lever and Ashby. On every other site PURA fills the form and
  you submit it.
- **Countdown.** After you fill an approved packet from the side panel, the panel shows "PURA
  will submit this application in 10 s" with a **Cancel** button. Cancel stops it. A fill from
  the keyboard shortcut or the right-click menu never submits.
- **Daily cap.** Each auto-submit uses one slot of today's cap when PURA starts it. The slot
  stays used even if the page then fails, and revoking or rebuilding does not give it back.
- **Once per approval.** PURA presses Submit for a packet at most once. Filling it again, today
  or on a later day, does not start another countdown. To let PURA try again, revoke the packet
  on the Approvals page and approve it again (that uses a new slot).
- **Logging.** If the employer's confirmation page opens within 30 s of the press, PURA logs the
  application in the tracker by itself. If not, it logs nothing and you press "I submitted this"
  once you have checked that the form went through. A click is not proof that it was received.
  When the panel says "PURA may have pressed Submit", check the employer's page before you send
  the form yourself, so it does not go twice.
- **PURA never** types a password, creates an account or solves a CAPTCHA.

PURA stops, and tells you to check the form and submit it yourself, when any of these is true:

| Stop                 | When                                                                                                         |
| -------------------- | ------------------------------------------------------------------------------------------------------------ |
| Off                  | auto-submit is off in your settings                                                                          |
| Not approved         | the packet is not approved, or it was rebuilt after you approved it                                          |
| Other site           | the form is not on Greenhouse, Lever or Ashby                                                                |
| Cap                  | today's cap is used up                                                                                       |
| Report               | the tracker did not save the fill report, or the page never reported back                                    |
| Page changed         | the page reloaded or moved on after the fill                                                                 |
| Too old              | the fill is more than two minutes old                                                                        |
| CAPTCHA              | a CAPTCHA is showing on the page                                                                             |
| Required field empty | a required field is still empty                                                                              |
| Not from the packet  | a required field was not filled from your packet or profile, or was only guessed by the on-device classifier |
| Attestation          | the page asks you to certify, sign or agree to something your profile does not answer                        |
| Resume               | the fill did not attach the packet's resume                                                                  |
| Submit button        | the page does not have exactly one Submit button                                                             |
| Already pressed      | PURA already pressed Submit for this packet under this approval                                              |
| Cancelled            | you pressed Cancel                                                                                           |
| Tracker              | the tracker refused the submit for another reason                                                            |

A stop before the claim uses no slot; a stop after it (the page refused the press) keeps the
slot used.

## Install (no Node needed)

`dist/` is a prebuilt copy of the extension. Open `chrome://extensions`, turn on
**Developer mode**, click **Load unpacked**, and pick the `extension/dist` folder.

## Change the code

From this folder, with Node and pnpm installed:

```
pnpm install --frozen-lockfile
pnpm test
pnpm build
```

`pnpm build` rebuilds `dist/`, writes a hash of the sources to `dist/kit-build.json`, and runs
the network guard on the build. Then press **Reload** on PURA in `chrome://extensions`.

## Licence

MIT. `LICENSE` keeps the upstream copyright and adds one for the career-kit changes.
