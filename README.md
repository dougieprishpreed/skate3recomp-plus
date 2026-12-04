# Welcome to New San Vanelona.

Visit Skate 2's iconic city from the in-game locations menu of Skate 3.

## Complete with:

- Skate 2's goals: Own the Spots, photos with magazine covers, films, S.K.A.T.E., races,
  follow-the-leader and contests, with their intros, voices and the pros who give them
- Skate 2's teleports and the Training Facility
- 40 spawn locations
- distant backdrop assets, skybox, clouds, water shader
- Skate 2's area looks: colour, fog, sky and bloom change from area to area
- animated vegetation, fountains, water surfaces, flags
- emissive lights, neon signs
- storefront glass, reflective skyscrapers
- transparent objects with correct properties, like the sails in Waterfront
- jumbotron video and indoor lighting in S.V. Stadium
- ambient audio around city, audio emitters like waves and birds
- original cars with audio, traffic patterns
- original peds with speech, animations and reactions; security guards who patrol, warn and chase
- all DLC maps, with their goals
- career saves in New San Van
- night mode, Skate 3 skybox mode

More skaters to play as: Jake Brown, Marc Johnson, Alex Chalmers, Big Black, Sammy, Mike and every pedestrian
of both games.

**Vulkan with native renderer is the default. Only tested in Windows.**

Many native renderer issues have also been resolved. These fixes affect all Skate 3 maps as well:

- particles: dust, grass, falling leaves, manhole steam, camera flashes
- contest crowds
- smoother camera and frame pacing
- fixed Hall of Meat bones
- ported motion blur and vignette shaders
- hair now looks normal in shadows
- enhanced shadows no longer briefly drop out
- feet no longer detach during forward man
- tattoos, dirt on clothes, scrapes on knees are all visible now
- enabled traffic lights in Skate 3 and New San Van
- original static effect on returning to placed marker
- no visible seams on player when returning to placed marker

Open the imgui interface with **RB+Start** or **ESC** and look in the **World** menu for:

- New San Van night mode
- unlocked ragdoll
- disable fall damage
- disable air timer
- disable Hall of Meat timer
- walk out of bounds
- no black screen out of bounds
- disable screen shake on high speed

## Known limitations

Emulated renderer is broken in New San Van, linux and macOS builds not yet tested.

Skater portraits in menus are off by default. With them on
(`skate3_native_render_scene_menu_rtt_passes = true` in settings.toml), Edit
Skater can freeze on its loading screen and then close the game for a skater
whose portrait still has to be generated. The cause is a wider problem still to
be fixed: when emulated rendering gets heavy, the picture can stop updating for
several seconds while the game keeps running, which is also why the emulated
renderer runs so poorly.

## Credits

Built on [Skate 3 Recomp](https://github.com/mchughalex/skate3recomp) and its
[rexglue SDK](https://github.com/mchughalex/rexglue-skate3) by
[mchughalex](https://github.com/mchughalex).

Fixes from community pull requests to those projects:

- [drewsipher](https://github.com/drewsipher): Linux and Steam Deck fixes
  ([rexglue-skate3#22](https://github.com/mchughalex/rexglue-skate3/pull/22)):
  picture freezing while the game keeps running, controllers not detected, a
  boot stall on the first frame, the post-event photo screen stalling, music
  skipping with a large audio buffer, an idle audio thread using a full CPU
  core, crashes leaking memory into `/dev/shm`, the system RenderDoc library
  loading into every run; and the Steam launcher
  ([skate3recomp#191](https://github.com/mchughalex/skate3recomp/pull/191))
- [spekulazarus](https://github.com/spekulazarus): macOS/Linux black screen at
  boot or after a resize during loading
  ([rexglue-skate3#7](https://github.com/mchughalex/rexglue-skate3/pull/7))
- [mrmos](https://github.com/mrmos): no startup abort when the log folder is
  read-only ([rexglue-skate3#3](https://github.com/mchughalex/rexglue-skate3/pull/3))
- [schillers14-lab](https://github.com/schillers14-lab): no seams on the player
  when returning to a placed marker
  ([skate3recomp#173](https://github.com/mchughalex/skate3recomp/pull/173),
  [rexglue-skate3#9](https://github.com/mchughalex/rexglue-skate3/pull/9))
- [andrewnakas](https://github.com/andrewnakas): map-load crash on Linux
  ([skate3recomp#131](https://github.com/mchughalex/skate3recomp/pull/131)),
  untextured surfaces on custom maps
  ([skate3recomp#130](https://github.com/mchughalex/skate3recomp/pull/130))
- [zeezme](https://github.com/zeezme): shirt vanishing or lagging while its cloth
  sim runs ([skate3recomp#166](https://github.com/mchughalex/skate3recomp/pull/166))
- [elespink](https://github.com/elespink): free-fly camera on Linux and macOS
  ([skate3recomp#148](https://github.com/mchughalex/skate3recomp/pull/148)); SDK
  build and code generator fixes
- [finwarman](https://github.com/finwarman): skater preset and team portraits in
  menus ([skate3recomp#205](https://github.com/mchughalex/skate3recomp/pull/205)),
  neon splines blended like the game
  ([skate3recomp#204](https://github.com/mchughalex/skate3recomp/pull/204)), crash
  details in the log ([skate3recomp#207](https://github.com/mchughalex/skate3recomp/pull/207))
- [Qvyn](https://github.com/Qvyn): steadier texture streaming
  ([skate3recomp#94](https://github.com/mchughalex/skate3recomp/pull/94))
- [rubensteezy](https://github.com/rubensteezy): DirectX 12 running out of
  descriptors in long sessions; an installed Title Update 3 used from the game
  folder ([skate3recomp#180](https://github.com/mchughalex/skate3recomp/pull/180))
- [5C8](https://github.com/5C8): DirectX 12 crashes on AMD graphics
- [TRYINGTHINGSYO](https://github.com/TRYINGTHINGSYO): window icon set without
  rewriting `skate3.exe`, which antivirus programs flagged
  ([skate3recomp#209](https://github.com/mchughalex/skate3recomp/pull/209))
- [cameronmorgzz-web](https://github.com/cameronmorgzz-web): macOS 60 Hz frame
  pacing and loading hangs
- [PolygonError](https://github.com/PolygonError) and
  [ecke101](https://github.com/ecke101): Linux window and controller input fixes
- [elripalda](https://github.com/elripalda): RecompLauncher Easy Setup support
  ([skate3recomp#211](https://github.com/mchughalex/skate3recomp/pull/211))
