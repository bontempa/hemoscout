# Troubleshoot an installation

Start with `docker compose ps` and `docker compose logs --tail=50 hemoscout`. Check the health probe with `docker compose exec hemoscout entrypoint.sh healthcheck`. Read logs privately before sharing excerpts.

## The page won’t open

- Open `http://ADDRESS:8877` with the address of the machine that runs Docker, not `localhost` from another computer. Check its firewall.
- For “This host name is not allowed”, open the page by IP address or add the name without a port to `HEMOSCOUT_HOSTS` and recreate the container. For a subpath, check `url_base` and keep the path intact at the proxy.
- If sign-in succeeds but the page prompts again, check that you use HTTPS with `secure_cookie = yes`. For rejected saves check Host, Origin and the [proxy rules](reverse-proxy.md). After repeated failures, wait 15 minutes before trying again.

## I forgot the password

With `password_file` configured, stop the service and use the same volume and IDs. In Bash, read the new password without echoing it or putting it in command history:

```bash
docker compose stop hemoscout
read -rs -p 'New password: ' password; printf '\n'
printf '%s\n' "$password" | docker compose run --rm -T hemoscout set-password
unset password
docker compose up -d hemoscout
```

Check that the reset command succeeded. Don’t delete the password file: that reopens first-run setup. If setup appears unexpectedly, stop the service and check the volume before continuing.

## The app test fails

Use the app URL as seen by the **container**, not the browser. On a shared Docker network, try `http://radarr:7878` with the correct base path. Check that both services share a network and that you chose the right app type and major version. Re-enter the key when changing the address. For HTTPS, use a hostname covered by the certificate and a trusted issuer.

## The app connects but nothing downloads

Check preview mode, pause, search hours and `TZ`. Look at Waiting for grace periods, tags, queue size and cooldowns. Check each pass separately. **Run now** still respects the caps. After a search, inspect the media app’s own history and indexer health. An accepted search doesn’t guarantee a grab.

## The service can’t write state

Check the mounted path, free space and owner IDs. Changing `PUID` doesn’t transfer old files. Stop all writers before correcting ownership. Keep the state directory private and writable. If a lock persists, check for another scheduler or worker. For a missing marker or damaged database, preserve all files and follow the [recovery notes](migration.md). Don’t delete the database to clear an error.
