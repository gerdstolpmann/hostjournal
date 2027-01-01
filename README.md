# hostjournal

`journal` keeps a journal of the changes made to a Linux host: files you register,
commands you run, and the reasons for both. Files may be anywhere in the file
system. Everything is stored in a single git repository.

`journal` is one Python script. It needs Python 3.9 or newer and git 2.28 or newer.

## Installation

```bash
sudo install -m 755 journal /usr/local/bin/journal
sudo journal init                   # creates /var/lib/hostjournal
```

For `journal last`, also add this to your `~/.bashrc` or `~/.zshrc`:

```bash
eval "$(journal shell-init)"
```

The journal is only accessible to root, so run `journal` as root or with `sudo`.
The entries carry the name of the user who called `sudo`.

## Usage

```bash
journal add /usr/local/bin/backup.sh     # register a file
journal edit /etc/nginx/nginx.conf       # edit, then record (registers if needed)
journal sync                             # record changes of all registered files
journal list                             # registered files and their state
journal forget /etc/old.conf             # stop tracking a file

journal run -- systemctl reload nginx    # run a command and record it
journal run -c 'ps ax | grep nginx'      # the same with shell syntax
journal last                             # record the previous command of this shell

journal open                             # entries without a reason
journal why 42 "Raise the upload limit"  # add the reason later
journal log                              # the journal
journal git log -p                       # any git command in the repository
```

`add`, `edit`, `sync`, `forget`, `run` and `last` also take the reason directly
with `-m "..."`, and a project with `-p NAME`.

Notes:

- `journal run` returns the exit status of the command. Under `sudo`, the command
  runs as root.
- Directories cannot be registered. To register all files in one:
  `find /etc/nginx -type f -exec journal add {} +`
- For a symlink, only the link itself is tracked, not its target.

## Projects

Entries can be assigned to a project, such as `network` or `docker`:

```bash
journal edit -p network /etc/hosts       # for a single entry
export JOURNAL_PROJECT=docker            # for everything from now on
journal run -p - -- uptime               # no project, despite the variable

journal project network 42 45-48         # assign or reassign entries
journal project - 42                     # remove the assignment
journal project                          # list projects with number of entries
journal log -p network                   # also: journal open -p network
```

If neither `-p` nor `JOURNAL_PROJECT` is given, a file keeps the project of its
latest entry. This also applies to a `journal sync` started by cron. Commands get
no project in this case.

`sudo` normally drops environment variables. To let it pass this one on, run
`sudo visudo -f /etc/sudoers.d/hostjournal` and add:

```
Defaults env_keep += "JOURNAL_PROJECT"
```

`journal last` passes the project on without this setting.

## Copying the journal to another machine

```bash
sudo journal git remote add origin ssh://git@server/host1.git
sudo journal git push -u origin main
```

To record and push regularly, e.g. in `/etc/cron.d/hostjournal`:

```
PATH=/usr/local/bin:/usr/bin:/bin
17 * * * * root journal sync >/dev/null; journal git push -q
```

## Secrets

Whatever is recorded stays in the git history, even after `journal forget`, and is
pushed along with it. `journal add` and `journal edit` therefore ask before recording a
file that is not world-readable. Command lines are recorded verbatim: do not use
`journal run` or `journal last` with passwords in arguments.

## Storage

```
/var/lib/hostjournal/
  files/etc/nginx/nginx.conf        copies under their original path
  meta.json                         registered files with owner, group and mode
  journal.jsonl                     one JSON object per entry
```

## Tests

```bash
python3 -m unittest discover tests
```
