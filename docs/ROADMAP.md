# Roadmap

## Next: installing into EffectCraft (priority)

Today: the one-line installer writes `CornFeed.jsx` into EffectCraft's `Scripts/ScriptUI Panels`
(native, Flatpak and macOS paths), `cornfeed effectcraft` reinstalls it, and every GitHub release carries
`CornFeed.jsx` for File > Scripts > Install ScriptUI Panel… Ideas to make it effortless:

- Detect EffectCraft being installed later (e.g. Steam Deck user adds it next week) and add the panel
  automatically at the next Corn Feed start, with a toast in the panel.
- An EffectCraft **Startup** script (`Scripts/Startup/`) that shows "Corn Feed is ready: Window >
  CornFeed.jsx" once after an install or update.
- Show "update available" inside the EffectCraft panel by reading Corn Feed's update state (needs
  EffectCraft's "Allow Scripts to Write Files and Access Network", or a file inside the project folder).
- Library tab in the EffectCraft panel: import the user's `.aep` / `.mogrt` straight into the project
  (`.mogrt` unpacked by Corn Feed first).
- macOS: test on a real Mac (paths, Corn Feed.app, Chrome app window, EffectCraft.app's bundled CLI).

## Later

- FilmCraft fork with a docked Corn Feed panel (Window menu), until FilmCraft ships a plug-in API.
- Editable template fields (`.mogrt` text) before rendering through EffectCraft.
- Windows (paths exist; untested).
