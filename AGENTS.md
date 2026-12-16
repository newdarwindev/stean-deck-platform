# Stean Deck Platform

## Active workflows

![Fixture guide](https://github.com/newdarwindev/stean-deck-platform/actions/workflows/fixture-guide.yml/badge.svg) [Fixture guide](https://github.com/newdarwindev/stean-deck-platform/actions/workflows/fixture-guide.yml)

![Fixture presentation](https://github.com/newdarwindev/stean-deck-platform/actions/workflows/fixture-presentation.yml/badge.svg) [Fixture presentation](https://github.com/newdarwindev/stean-deck-platform/actions/workflows/fixture-presentation.yml)

The guide calls the presentation workflow. Publish the Strix and Bazzite HTML guides, handbook PDFs, controller presentation PDFs and matching JSON indexes. Take reviewed fixture previews only from the pinned release manifest. Keep operational evidence, desktop captures, VM state and credentials outside the checkout. Test the full suite with `make test` and render the catalog with `make guide`.

## Live launcher sources

Keep managed Viewer launchers in `/home/deck/.local/bin` as symlinks to their Git-deployed sources under `/opt/stean/modules/desktop/viewer`. Do not install duplicate copies. When an older managed copy is found, print a `WARNING`, remove only the known managed path, and replace it with a symlink. Apply the same reconciliation during initial configuration and every Viewer refresh so Git updates take effect. For Bazzite deployment, sync the checked-out Git source to Bazzite and update only the required Viewer files; do not alter Strix or Lima.
