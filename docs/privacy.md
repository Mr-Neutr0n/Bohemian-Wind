# Privacy

Bohemian Wind is a program that runs on your own computer. This page says what it does with data. It applies to every
way of getting it: the setup program, the Microsoft Store and the source code.

## What stays on your computer

- Your projects, the measurement data you open, the turbine layouts, homes and other files you give it, and every
  result it makes. Projects are kept where you choose (by default `Documents\Bohemian Wind`).
- Its settings and its log, in the folder `.bohemian-wind` of your user folder.

The program has no account and no sign-in. It sends nothing about you, your projects or your use of it to Bohemian
Renewables or anyone else: no analytics, no crash reports, no advertising.

## What it downloads, and only when a project asks for it

| When | From | What the service receives |
|---|---|---|
| Long-term correction (step 2) | NASA POWER (power.larc.nasa.gov) | the site's latitude and longitude and the years asked for |
| Terrain for the wind map | the public SRTM tiles on Amazon S3 (elevation-tiles-prod) | which 1° tiles cover the site |
| "Get buildings" | OpenStreetMap through public Overpass servers; Microsoft's Global ML Building Footprints (Azure storage and its README on GitHub) | the area around the site, as a bounding box or tile names |

Like any web request, each of these also tells the service your computer's internet address, and the program names itself and its version (for example `bohemian-wind/0.3.9`). Their own privacy
terms apply to what they receive. The program asks for nothing else from the internet.

## AI assistants

The program has no AI assistant of its own. If you connect one (see [AI and your data](ai-and-data.md)), what it sees
and where it sends it is governed by that assistant, not by Bohemian Wind.

## Removing it

Removing the program (Settings, Apps) leaves your projects where they are. Delete the folder `.bohemian-wind` in your
user folder to remove its settings and log as well.

## Questions

Open an issue at [github.com/MugambiD/bohemian-wind/issues](https://github.com/MugambiD/bohemian-wind/issues).

Bohemian Renewables (Africa), December 2026.
