# Jarvis Core on Proxmox

How to run `jarvis-core/` in its own small container on the mini PC, so it is always on. Do this
after it has worked on the PC (its README and section 16 of the Home Assistant guide), because
problems are easier to see there.

It follows the same pattern as the alarm analytics container
([alarm-analytics.md](alarm-analytics.md)), with one difference: Home Assistant connects **to** this
service, so the container needs an address that does not change.

These steps were written without sight of this Proxmox host and have not been run. Note anything that
differs in the PR.

Rules, as everywhere in this project:
- The token and the Claude API key go only in the container's `/etc/jarvis-core.env`. Never in this
  repo, a PR, a commit or a chat.
- Stop the copy running on the PC once this one is in use, so it is clear which one answers.

## 1. Create the container

**Where:** Proxmox web UI → **Create CT**. Use the same Debian template as the analytics container
(section 1 of its guide if it is no longer downloaded).

| Tab | Setting |
|---|---|
| General | CT ID: the next free number. Hostname: `jarvis-core`. Set a root password and save it in your password manager. Leave **Unprivileged container** ticked. |
| Template | the Debian template |
| Disks | 4 GiB |
| CPU | 1 core |
| Memory | 512 MiB, swap 256 MiB |
| Network | bridge `vmbr0`, IPv4 **DHCP**. The wizard starts on **Static** with an empty address; a container left that way has no network at all. |
| DNS | leave as is |

Click **Finish**. Then select the container → **Options → Start at boot → Yes**, and click **Start**.

## 2. Give it a fixed address

Home Assistant will be told this container's address, so it must not change.

1. In the container's **Console**, log in as `root` and note the address after `inet` and the
   letters after `link/ether`:

   ```bash
   ip addr show eth0
   ```

2. In your router, add a DHCP reservation for that `link/ether` (MAC) address, the same way the Home
   Assistant VM's address was reserved (section 4 of the Home Assistant guide).

## 3. Install the service

In the container's console. If it will not paste, use **pve → Shell** and `pct enter` followed by the
container's ID.

1. Install Python's venv support and git:

   ```bash
   apt update && apt install -y python3-venv git
   ```

2. Get the code:

   ```bash
   git clone https://github.com/willsulli2004/SmartHomeHub.git /opt/SmartHomeHub
   ```

   **Until the M8 pull request is merged,** Jarvis Core exists only on its branch. Switch to it:

   ```bash
   git -C /opt/SmartHomeHub checkout milestone/M08-jarvis-core
   ```

   After the merge, switch back with `git -C /opt/SmartHomeHub checkout main` before updating.

3. Put the service where the systemd unit expects it, with its own Python environment:

   ```bash
   mkdir -p /opt/jarvis-core && cp -r /opt/SmartHomeHub/jarvis-core/jarvis_core /opt/SmartHomeHub/jarvis-core/plugins /opt/jarvis-core/
   ```

   Check it landed. The first must list `__main__.py`, `router.py`, a `prompts` folder and the
   rest; the second must list the plugin folders:

   ```bash
   ls /opt/jarvis-core/jarvis_core /opt/jarvis-core/plugins
   ```
   ```bash
   python3 -m venv /opt/jarvis-core/venv && /opt/jarvis-core/venv/bin/pip install -r /opt/SmartHomeHub/jarvis-core/requirements.txt
   ```

4. Create the user the service runs as. It has no password and cannot log in:

   ```bash
   useradd --system --no-create-home --shell /usr/sbin/nologin jarvis-core
   ```

## 4. Give it its settings

1. Create the settings file so that only root can read it:

   ```bash
   install -m 600 /dev/null /etc/jarvis-core.env && nano /etc/jarvis-core.env
   ```

2. Type these lines, with the same token as in the PC's `jarvis-core\.env` and your Claude API key in
   place of the two blanks:

   ```
   JARVIS_TOKEN=
   ANTHROPIC_API_KEY=
   JARVIS_PORT=8770
   JARVIS_MODEL=claude-opus-5-5
   JARVIS_EFFORT=low
   ```

   Three more lines (`HA_URL`, `HA_TOKEN`, `JARVIS_SATELLITE`) let plugins reach the home. They
   are added in section 17 of the Home Assistant guide.

3. Save with Ctrl+O, Enter, and leave with Ctrl+X.

## 5. Start it

```bash
cp /opt/SmartHomeHub/jarvis-core/deploy/jarvis-core.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now jarvis-core
```

Check it:

```bash
systemctl status jarvis-core --no-pager
```

**Pass: "active (running)", and the last line says it is listening on port 8770.**

## 6. Point Home Assistant at it

1. Stop the copy on the PC (Ctrl+C in its window).
2. In Home Assistant: **Settings → Devices & services → Jarvis Core → three dots → Delete**, then add
   the integration again (section 16.2 of the Home Assistant guide) with the container's address:
   `http://` + the address from step 2 + `:8770`.
3. Check **Settings → Voice assistants → Jewel** still has **Jarvis Core** as its conversation agent;
   pick it again if not.
4. Say "Hey Jarvis, test follow up". **Pass: it asks for a number and repeats yours back.**

## Day to day

| To | Run in the container |
|---|---|
| See what it is doing | `journalctl -u jarvis-core -n 50 --no-pager` |
| Restart it | `systemctl restart jarvis-core` |
| Change a setting | `nano /etc/jarvis-core.env`, then restart it |
| Update it | the three commands under "Updating" below |
| List the plugins | `cd /opt/jarvis-core && JARVIS_PLUGINS_DIR=/opt/jarvis-core/plugins venv/bin/python -m jarvis_core --env-file /dev/null plugins` |

The log has one line per request saying who answered. It never contains what was said.

### Updating
Run these in the container after a pull request is merged (or after switching branch to test one).

1. Get the new code:

   ```bash
   git -C /opt/SmartHomeHub pull
   ```

2. Replace the service's files and plugins, and install any new library. The old folders are
   removed first so that a deleted file or plugin does not linger:

   ```bash
   rm -rf /opt/jarvis-core/jarvis_core /opt/jarvis-core/plugins && cp -r /opt/SmartHomeHub/jarvis-core/jarvis_core /opt/SmartHomeHub/jarvis-core/plugins /opt/jarvis-core/ && /opt/jarvis-core/venv/bin/pip install -r /opt/SmartHomeHub/jarvis-core/requirements.txt
   ```

3. Refresh the systemd unit and restart:

   ```bash
   cp /opt/SmartHomeHub/jarvis-core/deploy/jarvis-core.service /etc/systemd/system/ && systemctl daemon-reload && systemctl restart jarvis-core && systemctl status jarvis-core --no-pager
   ```

What plugins have saved (scores and the like) is in `/var/lib/jarvis-core` and is not touched by
an update. Settings in `/etc/jarvis-core.env` are not touched either.

## Going back
`systemctl disable --now jarvis-core` stops it. Home Assistant then answers commands, timers and
alarms by itself, and questions get "Sorry, I couldn't understand that". To have Claude answer
through Home Assistant again, set Jewel's conversation agent back to **Claude conversation**
(section 13.6 of the Home Assistant guide).
