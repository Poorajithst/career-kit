# Mira for career-kit

A Chrome extension that fills job applications on Ashby, Greenhouse, Lever, Workday and iCIMS.
This copy is a fork of [Mira](https://github.com/hyunwoo312/mira) by Hyunwoo Kim (MIT licence),
changed to work with the career-kit tracker. Upstream Mira's own features (profile presets,
answer bank, on-device ML field classifier) are still here.

## What this copy adds

- **Fills from tracker packets.** With a token saved, Mira asks the local tracker
  (`http://127.0.0.1:5057`) for the packet that matches the page and fills from it. When no
  packet matches, nothing is filled.
- **Fill report.** After each fill, Mira tells the tracker what it filled and what it left for
  you, and lists the unfilled fields in the side panel.
- **Scoped token.** Mira uses its own token from `me/.autofill_token`. It works only on the
  autofill endpoints, not on the rest of the tracker's API.
- **Submit-log button.** After you submit an application, "I submitted this" logs it in the
  tracker with the exact resume that was attached.

The tracker and the extension agree on `autofill-contract.md` in this folder.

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
the network guard on the build. Then press **Reload** on Mira in `chrome://extensions`.

## Licence

MIT. `LICENSE` keeps the upstream copyright and adds one for the career-kit changes.
