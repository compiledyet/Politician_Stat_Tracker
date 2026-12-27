<img width="256" height="256" alt="image" src="https://github.com/user-attachments/assets/75ec2c9b-6a53-42a1-9b83-2683b490ca30" />

# Politician Stat Tracker

A free, open-source, dark-themed app for Windows, Linux and Android that shows public data about
members of the U.S. Congress, the Supreme Court, state officials and mayors. It is not affiliated with any government
body, party or campaign.

> **This app was vibe-coded.** The code was created by Claude, Anthropic's AI model, directed by a
> person. If you prefer applications that are not vibe-coded, this one is not for you.
> Co-Authored-By: Claude <noreply@anthropic.com>

> **Provided as is.** The software comes with no warranty of any kind, and you use it at your own
> risk. See the [license](LICENSE).

**Status:** version 0.3 ([what changed](CHANGELOG.md)). The Open States and CivicGrid lookups have not
yet been tried with real keys, and the Android app has mostly been tested on virtual phones.

## What it shows

### Congress

For every current senator, representative and non-voting delegate:

| Tab | Contents |
| --- | --- |
| **Overview** | Photo, age, party, state or district, time in office, next regular election, past terms |
| **Bills** | Bills sponsored and cosponsored, with dates and latest action |
| **Votes** | Every roll-call vote, including "Present" and "Not Voting" |
| **Donors** | Top 5 PACs and committees, and top 5 employers of individual donors |
| **Committees** | Roles, what each committee covers, hearings, recently referred bills |
| **Finances** | Disclosed stock trades, with links to the original reports |

You can search and filter members, sort and resize table columns, and export tables to CSV.

### Map

Choose a state, then a county, then a town, on the map or by searching, to see who represents it:

| Level | Who is listed |
| --- | --- |
| **Federal** | Senators, and the House members whose districts overlap the place |
| **State** | Governor, other statewide officials, and the legislators whose districts overlap the place |
| **Local** | The mayor or town leader, where a free source lists one |

Members of Congress open in the Congress tab. State legislators have an overview, committees and
bills; other officials have an overview. **Most towns have no mayor listed, and no free national
source covers council members or county officials.** The app says so where data is missing.

States, counties and many towns have the color of the party that won there in the November 2026 election, and the
map names the race it shows: U.S. Senate, or governor where there was no Senate race, or all U.S.
House votes together where there was neither. Point at a place, or see the list, for the percentages.
Many towns have no color, because [their results are not available](#about-the-data).

Drag to move the map, and use the mouse wheel or the buttons to zoom. The list of places below the
map does the same job from the keyboard: press Enter to open one. **Export CSV** saves the officials
shown for a place.

### Supreme Court

The sitting justices, and every ruling with an opinion of the Court from the past 365 days:

| Part | Contents |
| --- | --- |
| **Rulings** | What was decided, how each justice voted, the Court's own words on who joined whom, and a link to the opinion |
| **Overview** | A justice's photo, position, time in that position, age, and who appointed them |
| **Votes** | How the justice voted in each ruling, what they wrote, and a count of each kind of vote |
| **Finances** | Their latest financial disclosure report: outside positions and income, paid travel, gifts, debts and investments |

The first download reads about 75 opinions and takes two or three minutes, because the Court's site asks
automated visitors to go slowly. Later updates read only what is new. No key is needed.

## Download

- **Windows:** get `PoliticianStatTracker.exe` from the
  [releases page](https://github.com/compiledyet/Politician_Stat_Tracker/releases). It is a complete
  app with nothing to install. It is not signed, so Windows SmartScreen or antivirus software may
  warn about it or block it. If so, you can run the app from source instead.
- **Linux:** there is no download yet. [Run it from source](#run-from-source), or
  [build the AppImage](#build-the-packages) yourself.
- **Android:** get the `.apk` file from the same
  [releases page](https://github.com/compiledyet/Politician_Stat_Tracker/releases) and open it on a
  64-bit phone with Android 8 or newer. Android asks you to allow installs from the app you opened it
  with. The app does not update itself: install a newer `.apk` over it to keep your data.

## Run from source

Needs Python 3.10 or newer.

Windows:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m politician_stat_tracker
```

Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m politician_stat_tracker
```

If you move the project folder and see `No module named politician_stat_tracker`, run the
`pip install` line again from the new folder.

The app downloads the member list on first start and each tab's data when you first open it. The
map downloads state officials when first opened, and town outlines once for each state. After
that it works offline, and updates data that is more than 24 hours old.

The first download of Senate votes takes 15 minutes or more, because the Senate site blocks visitors
who download quickly. It runs in the background, newest votes first, and resumes if interrupted.

## API keys

The member list, Overview, Votes, Finances and the map need no key. Bills and Committees (from
Congress.gov) and Donors (from OpenFEC) share one free key from
[api.data.gov](https://api.data.gov/signup/). Enter it under **Settings > API keys**, where **Test**
checks it on both sites.

Two more free keys are optional, and entered in the same place:

- [Open States](https://open.pluralpolicy.com/accounts/signup/) adds the bills of state legislators.
- [CivicGrid](https://www.civicgrid.org/login), a beta service, adds more mayors and town leaders. A
  free key allows 100 requests a day. The app asks once for each town you open that has no known
  mayor, and keeps the answer for 30 days.

Keys are saved in Windows Credential Manager, or in GNOME Keyring / KWallet on Linux. Without a
keyring they are kept in memory until the app closes. You can also set `PST_API_KEY`,
`PST_OPENSTATES_KEY` and `PST_CIVICGRID_KEY`, which take priority. Keys are never written to a plain
file.

## Android app

The Android app shows the same information as the desktop app. It needs a 64-bit phone with Android 8
or newer. Lists are cards that open when tapped, and the button beside them filters and sorts. The share
button sends a list to another app as a CSV file. **Search** in the bottom menu finds members on the
Congress tab, places on the Map tab and rulings on the Court tab.

[API keys](#api-keys) work as on the desktop: enter your own under **Settings > Add or change keys**. They
are encrypted by the phone's secure storage and left out of backups, so enter them again on a new phone.

On the map, tap a place to open it, pinch or use the buttons to zoom, and pull the panel up for the full
list. The panel also lists every place, for use with a screen reader. The Back button goes up one level.

Its screens are written for Android, and use the same Python code as the desktop app for data. The
first download of Senate votes goes on when you leave the app, with a notification that can stop it.

## Tests

```
python -m pytest            # offline, no keys needed
python -m pytest -m live    # checks the real data sources
```

The Android screens have their own tests, which need an emulator or a phone:

```powershell
cd android
.\gradlew.bat connectedDebugAndroidTest
```

## Build the packages

```
python -m pip install -e ".[build]"
python -m PyInstaller --noconfirm packaging/politician-stat-tracker.spec
bash packaging/build_appimage.sh      # Linux only
python packaging/smoke_test.py dist/PoliticianStatTracker.exe
```

`packaging/make_map_data.py` rebuilds the shipped map data when the Census Bureau publishes new
boundaries. It also explains what to review by hand. `packaging/make_election_data.py` rebuilds the
election results, for later counts or the next election; `packaging/town_results.py` holds the rules
for towns. `packaging/make_disclosures.py` rebuilds the justices' financial reports, which come out once
a year, and explains which files to save by hand first.

The Linux build makes `PoliticianStatTracker-x86_64.AppImage`. Make it executable with `chmod +x`. If
it reports that FUSE is missing, run it with `--appimage-extract-and-run`. The Linux version has not
been tested since the map was added.

## Build the Android app

Needs the [Android SDK](https://developer.android.com/studio), a Java 17 or 21 JDK and Python 3.13. Put
the SDK's location in `android/local.properties`, for example `sdk.dir=C\:/Android/Sdk`, then:

```powershell
cd android
.\gradlew.bat assembleDebug
```

This makes a test app at `android/app/build/outputs/apk/debug/app-debug.apk`. It installs beside the
released app.

To make a signed release on Windows, run this from the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File android\release.ps1
```

The first time, it makes a signing key in your user folder and asks you to choose a password. Back up
both: every later version must be signed with the same key. Never add the key to the repository.

## About the data

- The data can be late, incomplete or wrong. Check the original source before relying on it.
- Federal law restricts commercial use of campaign donor records and of members' and justices'
  financial disclosure reports.
- Bills, votes and committee activity start with the 119th Congress (January 2025).
- "Present" is counted separately from "Not Voting", which usually means absent. Quorum calls are
  left out of both. The House Clerk leaves the Speaker out of votes they did not cast.
- Donors cover the member's latest campaign for their current chamber. PAC and committee totals come
  from the campaign's own reports (Form 3, lines 11b and 11c), before any refunds. Joint fundraising
  transfers and outside spending are not included.
- Employer totals add up personal gifts by the employer each donor wrote down. They are close, not
  exact: spellings vary, and very small amounts are not read. Individual donors are never shown.
- Trades are what members report, in the ranges they report. The app never adds up or estimates
  values. "Days to disclose" counts from the trade to the filing. An amended report can repeat trades
  from an earlier one.
- Some members file trades on paper. The app lists those reports but cannot read their trades. Assets
  are in the annual reports, which the app links to.
- The Senate site requires each visitor to agree to a statement on prohibited uses. The app shows it
  and downloads Senate reports only after you agree, once each time you start the app. If the site
  refuses the app, use the link to the site instead.
- The app reads the justices' votes from the text of each opinion, so a misreading is possible. The
  opinion itself is one click away. "Agreed with result only" means they did not join the majority's
  reasoning, and "Partly dissented" that they agreed with part of the result.
- An unsigned opinion names only the justices who chose to disagree publicly. The others are shown as
  "No dissent noted", which does not prove they agreed.
- Orders without an opinion of the Court are not listed. That leaves out most emergency orders and all
  refusals to hear a case.
- The justices' financial reports come with the app and do not update by themselves. The judiciary's
  [own database](https://pub.jefs.uscourts.gov/) makes each visitor register, so they were read from the
  copies that [Fix the Court](https://fixthecourt.com/2025disclosures/), a nonprofit, posts. The app
  links to both. They cover 2025, and values are the ranges reported.
- The map lists officials whose districts overlap a place, so not all of them represent every address
  in it. It uses the Census Bureau's 2025 lines, and ignores overlaps under 1% of both the place and
  the district, which are nearly always differences in how borders were drawn.
- Nine states elected their House members in November 2026 from newer lines (Alabama, California,
  Florida, Louisiana, North Carolina, Ohio, Tennessee, Texas and Utah). From January 3, 2027, the map
  lists all House members of those states until its lines are updated. Some states may also have
  changed their legislative districts.
- The map's colors show who won one race, not which party runs a place. Shares are of all votes
  counted. In Indiana, Missouri, North Dakota, Utah and Washington they add up every U.S. House race,
  which can differ from who won most seats. The results were read on December 26, 2026, and some
  states had not certified theirs. The county figures of Kansas and Ohio are from an earlier count with
  about 98% of the votes, so very close counties there could be wrong.
- About 8,000 of the 36,000 towns have a color: nearly all in Connecticut, Massachusetts, Minnesota, New
  Hampshire, Rhode Island and Vermont, many in Michigan, New Jersey, New York and Pennsylvania, and
  cities elsewhere that are a whole county, such as San Francisco, Denver and Virginia's independent
  cities. In other states precincts cross town borders, so a town's result could only be guessed. Counties
  whose precincts do not add up to the published result, and towns whose name is ambiguous, are left
  out. Villages in Michigan, New York and Vermont vote with the town around them, so they have no color.
- Alaska counts votes by state House district, so its boroughs have no color. Neither do Kalawao County,
  Hawaii, D.C. and the territories, which the source does not cover.
- Some districts are not on the Census map, such as New Hampshire's floterial districts and Maine's
  tribal seats. Those legislators are listed only on the state's page.
- Towns are places with their own government, including townships where they have one. Connecticut
  uses the Census Bureau's planning regions in place of counties.
- State officials and mayors come from volunteers and can be out of date. ⚠ marks a listed term that
  has ended. State legislators' photos are downloaded from the address in their record, usually the
  legislature's own site.
- Photos of members of Congress are official portraits, downloaded when you first open a member and
  kept on your computer or phone. They come from
  [unitedstates/images](https://github.com/unitedstates/images) (public domain), then the House
  Clerk, then the [Biographical Directory](https://bioguide.congress.gov/).
- Sources: [congress-legislators](https://github.com/unitedstates/congress-legislators) (CC0), the
  [House Clerk](https://clerk.house.gov/Votes), the
  [Senate](https://www.senate.gov/legislative/votes_new.htm),
  [Congress.gov](https://api.congress.gov/), the
  [House](https://disclosures-clerk.house.gov/) and [Senate](https://efdsearch.senate.gov/)
  financial disclosure sites, the [Supreme Court](https://www.supremecourt.gov/),
  [Fix the Court](https://fixthecourt.com/), [OpenFEC](https://api.open.fec.gov/developers/),
  [Open States](https://github.com/openstates/people) (public domain), the
  [Census Bureau](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html),
  [Call the Map](https://www.callthemap.com/results/data) for election results
  ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); partly compiled by
  [civicAPI](https://civicapi.org/) and Wikipedia; town results also from
  [OpenElections](https://openelections.net/) and the
  [Minnesota Secretary of State](https://electionresults.sos.mn.gov/); reduced here to the winner and shares)
  and, optionally, [CivicGrid](https://www.civicgrid.org/).

## License

Released under the [MIT License](LICENSE). You may use, copy, change, share and sell the software,
as long as you keep the copyright and license notice. It is provided "as is", without warranty, and
the authors are not liable for any damages from its use.

The license covers this project's code, not the data the app downloads. Some of that data has its own
legal limits, described in [About the data](#about-the-data).

The interface uses Qt for Python (PySide6) under the LGPL v3. The packaged downloads include the
licenses of the other libraries they contain; the LGPL and GPL texts are in `packaging/licenses`.
The Android app uses Jetpack Compose (Apache 2.0) and Chaquopy (MIT) instead of Qt. Its
licenses are listed under **Settings > Open-source licenses**.
