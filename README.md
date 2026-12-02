# GitFollowAudit

GitFollowAudit is a read-only Python CLI that reports which GitHub accounts the authenticated user follows but that do not follow them back. It never unfollows accounts or changes GitHub data.

## Setup

1. Create a fine-grained personal access token at GitHub: **Settings → Developer settings → Personal access tokens → Fine-grained tokens**.
2. Limit the resource owner to your account and grant the minimum **Followers: Read-only** permission. No write permissions are needed.
3. Create a virtual environment and install dependencies:

   ```sh
   python3 -m venv .venv
   . .venv/bin/activate
   pip install -r requirements.txt
   ```

4. Set the token in the environment (or put `GITHUB_TOKEN=...` in a local `.env` file):

   ```sh
   export GITHUB_TOKEN='your-token'
   ```

Never commit or share the token. `.env` is ignored by Git.

## Usage

```sh
python main.py
python main.py --plain
python main.py --json
python main.py --csv
```

The default interactive report uses Rich for a styled, terminal-width-aware
summary and relationship tables, with progress indicators while GitHub data is
being fetched. Use `--plain` for a simple text report. The `--json` and `--csv`
options emit only machine-readable data to standard output (errors go to
standard error); they do not display Rich output or progress indicators.

The default output contains totals and usernames for:

- `Not following back`: accounts you follow who do not follow you.
- `You don't follow back`: accounts following you whom you do not follow.
- `Mutual`: accounts you both follow.

The tool requests `/user/followers` and `/user/following` with 100 results per page and follows pagination links until complete. Usernames are compared case-insensitively.
