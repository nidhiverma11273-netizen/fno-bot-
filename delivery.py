name: Delivery Money Scanner
on:
  workflow_dispatch:
  schedule:
    # 16:30 IST = 11:00 UTC, Mon-Fri
    - cron: '0 11 * * 1-5'
jobs:
  delivery:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - run: pip install requests --upgrade
      - run: python delivery.py
        env:
          BOT_TOKEN: ${{ secrets.BOT_TOKEN }}
          CHAT_ID: ${{ secrets.CHAT_ID }}
