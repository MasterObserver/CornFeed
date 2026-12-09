# Example Pack

Copy this whole folder into your Corn Feed Packs folder
(`~/Documents/Corn Feed/Packs` by default), then:

1. Rename the folder.
2. In `manifest.json`, change `"id"` to something unique (for example `yourname.titles`) and `"name"`.
3. Edit, add or remove items. Formulas and controls are explained in `CORN_FEED_PACK_FORMAT.md`
   and `ADDING_ANIMATION_PRESETS.md`.
4. In Corn Feed press **Reload Packs** (the refresh icon next to PACKS). No restart needed.

Previews: put `previews/<item id>.mp4` (or .webm/.gif/.png/.jpg) next to the manifest, or set
`"preview"` on an item. Animation items without a preview get a live preview drawn from their formulas.
