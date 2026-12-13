#!/bin/sh
# Double-click this file to publish CornFeed 0.6.0.
# It commits the EffectCraft panel update, pushes to GitHub, and triggers the release workflow.
# GitHub builds, signs, and publishes; running CornFeed instances pick it up on next launch.
cd "$(dirname "$0")"
cd ~/cornfeed
exec ./tools/publish.sh 0.6.0 "EffectCraft panel: Library and Templates tabs, Edit tab (Reveal / Copy / Reset), HTTP service client, transition center marker, tag system"
