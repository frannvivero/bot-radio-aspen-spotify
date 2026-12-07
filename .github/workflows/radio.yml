name: Radio a Spotify
on:
  schedule:
    - cron: "7,27,47 * * * *"
  workflow_dispatch:
permissions:
  contents: read
concurrency:
  group: radio
jobs:
  bot:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - run: python3 bot.py
        env:
          SPOTIFY_CLIENT_ID: ${{ secrets.SPOTIFY_CLIENT_ID }}
          SPOTIFY_CLIENT_SECRET: ${{ secrets.SPOTIFY_CLIENT_SECRET }}
          SPOTIFY_REFRESH_TOKEN: ${{ secrets.SPOTIFY_REFRESH_TOKEN }}
          PLAYLIST: ${{ vars.PLAYLIST }}
          HORARIO: ${{ vars.HORARIO }}
          DIAS: ${{ vars.DIAS }}
          DESDE: ${{ vars.DESDE }}
          HASTA: ${{ vars.HASTA }}
