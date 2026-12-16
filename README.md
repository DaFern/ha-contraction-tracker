# Contraction Tracker

Time contractions, see how far apart they are, and keep a shared record in Home Assistant.

> **A logging aid, not a medical device.** Follow your maternity team’s advice.
> Other authorised household users may see the records.

<!-- ha-marketplace:exclude-start -->
[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=DaFern&repository=ha-contraction-tracker&category=integration)
<!-- ha-marketplace:exclude-end -->

<img src="docs/images/tracker-phone.png" width="300" alt="Contraction Tracker on a phone, showing the timer, recent contractions and their intensity using example records">

## Get started

You need Home Assistant **2026.11 or later** and a working connection. No YAML or dashboard setup is needed.

<!-- ha-marketplace:exclude-start -->
**Install.** Select the Marketplace button above, then **Open link**. The first time you use Marketplace, read its notice before continuing. If asked, connect GitHub and open the link again. Choose **Add** if Home Assistant offers to add the custom repository. Select **Install**, then **Install** again to confirm.

**Follow any restart prompt.** If setup opens straight away, you can skip the restart.
<!-- ha-marketplace:exclude-end -->

**Set up Contraction Tracker.** If setup doesn’t open, go to **Settings → Devices & services → Add integration** and search for **Contraction Tracker**.

**Phone notifications are optional.** Choose **No phone notifications** to use just the tracker, or select a phone with the Home Assistant Companion app for Android. Read and acknowledge the limitations, then select **Submit**.

**Open Contraction Tracker from the sidebar** and tap **Start recording**.

## Time a contraction

Tap **Start contraction** when it begins and **Stop contraction** when it ends. Choose **Mild**, **Moderate** or **Strong**. The tracker shows how long each contraction lasted and the time from the start of one to the start of the next. Tap a recent entry to correct it.

## What’s been tested

[Stable 0.5.0](https://github.com/DaFern/ha-contraction-tracker/releases/tag/v0.5.0) passed [automated checks](https://github.com/DaFern/ha-contraction-tracker/actions/runs/49803677191) and [clean install and beta 2 upgrade tests](https://github.com/DaFern/ha-contraction-tracker/actions/runs/49801400721) on Home Assistant 2026.11.0 and 2026.11.3. Tests covered browser recording, restart recovery and reconnecting after going offline.

The [Marketplace link and installation](https://github.com/DaFern/ha-contraction-tracker/actions/runs/49811366675) also worked on 2026.11.3 with phone notifications off. The project owner separately confirmed the Android notification workflow on a physical phone.

[Manual installation](docs/GUIDE.md#manual-installation) · [Dashboard card](docs/GUIDE.md#dashboard-card) · [Limits](docs/GUIDE.md#requirements-and-limitations) · [Privacy](docs/PRIVACY.md) · [Developer guide](docs/GUIDE.md#development-checks)

[Supporting the project](https://buymeacoffee.com/Badger182) is optional. All functionality remains available without it.

[MIT licence](LICENSE)
