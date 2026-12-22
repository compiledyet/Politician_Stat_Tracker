# Politician Stat Tracker

A free, open-source, dark-themed desktop app for Windows and Linux that shows public data about
members of the U.S. Congress. It is not affiliated with any government body, party or campaign.

> **This app was vibe-coded.** The code was created by Claude, Anthropic's AI model, directed by a
> person. If you prefer applications that are not vibe-coded, this one is not for you.
> Co-Authored-By: Claude <noreply@anthropic.com>

> **Provided as is.** The software comes with no warranty of any kind, and you use it at your own
> risk. See the [license](LICENSE).

**Status:** version 0.1 .

## What it shows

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

## Download

Releases have two files, each a complete app with nothing to install:

- **Windows:** `PoliticianStatTracker.exe`. It is not signed, so Windows SmartScreen or antivirus
  software may warn about it or block it. If so, you can run the app from source instead.
- **Linux (64-bit):** `PoliticianStatTracker-x86_64.AppImage`. Make it executable first with
  `chmod +x`. If it reports that FUSE is missing, run it with `--appimage-extract-and-run`.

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

The app downloads the member list on first start and each tab's data when you first open it. After
that it works offline, and updates data that is more than 24 hours old.

The first download of Senate votes takes 15 minutes or more, because the Senate site blocks visitors
who download quickly. It runs in the background, newest votes first, and resumes if interrupted.

## API key

The member list, Overview, Votes and Finances need no key. Bills and Committees (from Congress.gov)
and Donors (from OpenFEC) share one free key from [api.data.gov](https://api.data.gov/signup/). Enter
it under **Settings > API key**, where **Test** checks it on both sites.

The key is saved in Windows Credential Manager, or in GNOME Keyring / KWallet on Linux. Without a
keyring it is kept in memory until the app closes. You can also set `PST_API_KEY`, which takes
priority. The key is never written to a plain file.

## Tests

```
python -m pytest            # offline, no keys needed
python -m pytest -m live    # checks the real data sources
```

## Build the packages

```
python -m pip install -e ".[build]"
python -m PyInstaller --noconfirm packaging/politician-stat-tracker.spec
bash packaging/build_appimage.sh      # Linux only
python packaging/smoke_test.py dist/PoliticianStatTracker.exe
```

GitHub Actions does the same for every push to `main`. Pushing a tag such as `v0.1.0` also creates a
draft release with both files.

## About the data

- The data can be late, incomplete or wrong. Check the original source before relying on it.
- Federal law restricts commercial use of campaign donor records and of members' financial
  disclosure reports.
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
- Photos are official portraits, downloaded when you first open a member and kept on your computer.
  They come from [unitedstates/images](https://github.com/unitedstates/images) (public domain), then
  the House Clerk, then the [Biographical Directory](https://bioguide.congress.gov/).
- Sources: [congress-legislators](https://github.com/unitedstates/congress-legislators) (CC0), the
  [House Clerk](https://clerk.house.gov/Votes), the
  [Senate](https://www.senate.gov/legislative/votes_new.htm),
  [Congress.gov](https://api.congress.gov/), the
  [House](https://disclosures-clerk.house.gov/) and [Senate](https://efdsearch.senate.gov/)
  financial disclosure sites, and [OpenFEC](https://api.open.fec.gov/developers/).


## License

Released under the [MIT License](LICENSE). You may use, copy, change, share and sell the software,
as long as you keep the copyright and license notice. It is provided "as is", without warranty, and
the authors are not liable for any damages from its use.

The license covers this project's code, not the data the app downloads. Some of that data has its own
legal limits, described in [About the data](#about-the-data).

The interface uses Qt for Python (PySide6) under the LGPL v3. The packaged downloads include the
licenses of the other libraries they contain; the LGPL and GPL texts are in `packaging/licenses`.
