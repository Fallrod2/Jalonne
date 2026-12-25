# Configuration

Jalonne reads Git settings and accepts explicit assignment checklists. The local branch supplies branch.<name>.remote and branch.<name>.merge if available. Missing values default to origin and the current branch. As in Git, when the remote, pushRemote or pushDefault setting has several values, for example a global value and a local override, the last one applies. Several branch.<name>.merge values are ambiguous and leave the target unknown. An explicit remote bypasses both settings. An explicit branch or tag replaces the ref. A branch that tracks another local branch, as after `git switch -c feat --track main`, has "." as its remote. The target is then unknown. Choose the remote with `--remote`. A remote is unsupported if its URL leads back to the inspected repository, including through another linked worktree, a checkout sharing its `refs` directory, a symlink or `insteadOf`. A separate local bare repository remains a valid remote. Remote names accept ASCII letters, digits, dot, underscore and hyphen, with no leading hyphen. If `branch.<name>.pushRemote` or its fallback `remote.pushDefault` selects a different destination, the inferred target is unknown. Use `--remote` to resolve it. Jalonne never infers a submission ref from push settings, and checks that they do not send the current branch elsewhere. When no remote, branch or tag is named, the target is unknown if a `remote.<name>.push` refspec of that remote maps the current branch to another ref than the inferred one, including `HEAD:...`, wildcard and matching (`:`) forms. Refspecs that leave the current branch out redirect nothing. Without such refspecs, `push.default` set to `current` or `matching` has the same effect when the upstream branch has a different name, because `git push` then updates the branch of the same name. `upstream` follows the inferred ref. The default, `simple`, and `nothing` never push the current branch to another ref, so the upstream stays the target even where Git would refuse a plain push. `remote.<name>.mirror` is not examined. Specify the branch or tag from your assignment instructions with `--branch` or `--tag`.

With `--branch NAME` and no `--remote`, the settings of the local branch NAME choose the remote, whatever is checked out: `branch.NAME.remote`, with the push remote rule above applied to NAME. A detached HEAD or another checked-out branch never selects a different remote. If NAME has no remote setting, or exists only on the server, receipt uses the only remote with a URL, whatever its name. With several, it uses `origin` only if NAME's pushRemote, `remote.pushDefault`, or the remote or pushRemote of the branch in HEAD is `origin`. Otherwise the target is unknown with `several remotes for this branch; choose with --remote`. When neither a push setting nor NAME itself decides and the branch in HEAD has another remote or push remote, the target is unknown with `the named branch has no remote setting; choose with --remote`. Without `--branch`, a current branch that has no remote setting still defaults to `origin`, so name the submission remote when you have several.

A tag belongs to no branch. With `--tag` and no `--remote`, the branch in HEAD still supplies the remote, with the push remote rule above. On a detached HEAD, or when that branch has no remote setting, receipt uses the only remote with a URL, whatever its name. With several, it does not fall back to `origin`: the target is unknown with `several remotes for this tag; choose with --remote`, unless `remote.pushDefault` or the pushRemote of that branch is `origin`. If either selects another remote, the push remote rule leaves the target unknown. `--remote` always wins, so name the submission remote when you have several. The `remote` line always shows the name of the remote that was checked, never its address.

## SSH command

A live receipt of an SSH remote uses your own SSH command. It follows Git's order: `GIT_SSH_COMMAND`, then `core.sshCommand` from your global Git configuration (including its `include` and `includeIf` files) or from the environment, then `GIT_SSH`. System and repository `core.sshCommand` settings are never used, nor is a global file selected by a relative path. For a per-course identity, use a global [conditional include](https://git-scm.com/docs/git-config#_conditional_includes) or your SSH configuration.

The command must be `ssh` or an absolute path ending in `/ssh`, followed by plain or quoted options. A leading `~/` expands to your home directory. Common connection and identity options are accepted, such as `-i`, `-F`, `-p`, `-J`, `-o IdentitiesOnly=yes` or `-o IdentityFile=~/.ssh/school`. Every file must be absolute or start with `~/`, because `ssh` starts in the inspected repository and a relative path could select a file from it. Options that start a program or load a library, such as `ProxyCommand` and `PKCS11Provider`, are refused. Put them in your own SSH configuration file, which is trusted as it is. Jalonne refuses other programs and wrappers, variables, substitutions, globs, redirections and command separators. It puts `BatchMode=yes`, `StrictHostKeyChecking=yes` and `UpdateHostKeys=no` before your arguments, so they cannot be overridden and no password or passphrase is asked. Load a protected key into your SSH agent first.

The receipt adds a SKIPPED `ssh_command` check when a repository or system setting is ignored, when your command is unsupported or cannot be read, or when the remote's user or host contains unusual characters. In the last three cases the built-in `ssh` runs instead. The check does not change the exit code and never prints the command.

Both commands are `ssh`, so a live receipt always uses its option syntax, for example `-p` for the port. `ssh.variant` and `GIT_SSH_VARIANT`, which describe another program such as PuTTY's `plink`, do not apply.

## HTTPS certificates

Git checks the certificate of an HTTPS server unless you turn that off. With the check off, anyone between you and the server, for example on shared Wi-Fi, can answer in its place and receive the credentials that Git sends. A live receipt then adds an `https_identity` WARNING (exit 1), because the advertised commit may not come from the real server.

If your school uses its own certificate authority, trust its certificate instead of turning the check off. Get the certificate file from your school through a channel you trust, confirm that the address below is the one in your remote, then run:

    git config --global http.https://git.school.example/.sslCAInfo ~/certificates/school.pem

Limit the setting to that server as shown, because the file replaces the usual list of authorities. Then find what turned the check off:

    git config --show-origin --show-scope --get-regexp '^http\..*sslverify$'

Remove each `false` value from the file shown, for example with `git config --global --unset http.sslVerify`, and stop setting `GIT_SSL_NO_VERIFY`. Git turns the check off whenever this variable exists, even if it is empty or 0. If you sent a password or token while the check was off, consider replacing it.

Receipt follows Git's rules: the effective URL after `insteadOf`, every configuration scope and included file, and `http.<url>.sslVerify`, where the most specific match wins over the general setting. The check is UNKNOWN (exit 2) when the settings cannot be read, when one of them is not a boolean, or when the answer depends on a `http.<url>` setting whose user or path contains escapes, spaces or `.` segments. Write that setting for the server only, as above, to resolve it.

## Other remote settings

A live receipt of a local path or `file://` remote always runs the standard `git-upload-pack` and ignores `remote.<name>.uploadpack`. For an SSH remote, that setting names a program on the server and still applies.

A live receipt never queries an `http://` or `git://` address, whatever `protocol.allow` says. The address is read after `url.<base>.insteadOf`, so a rule such as `git config --global url.https://git.example.org/.insteadOf http://git.example.org/` lets receipt use HTTPS for every clone from that server. See the [supported transports](commands.md#receipt).

HTTP cookies are saved only on your own instruction. If `http.saveCookies` is on and either that setting or `http.cookieFile` comes from the repository, in the general or the per-server form, a live receipt of an HTTPS remote does not query it: `remote_commit` is UNKNOWN with `repository cookie settings; remote not queried` and the exit code is 2. Remove the setting from the repository, or put both in your global configuration.

## Checklists

Use repeated --require flags for individual paths or --spec FILE for a [reviewed assignment checklist](rules.md). No tracked configuration grants permission to run commands. See the decisions on [format](decisions/001-configuration.md) and [diagnostics](decisions/004-checklist-diagnostics.md).

Set `JALONNE_GIT_TIMEOUT` to raise or lower the [Git time limit](commands.md#git-time-limit).
