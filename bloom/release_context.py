# Software License Agreement (BSD License)
#
# Copyright (c) 2026, Open Source Robotics Foundation, Inc.
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
#
#  * Redistributions of source code must retain the above copyright
#    notice, this list of conditions and the following disclaimer.
#  * Redistributions in binary form must reproduce the above
#    copyright notice, this list of conditions and the following
#    disclaimer in the documentation and/or other materials provided
#    with the distribution.
#  * Neither the name of Open Source Robotics Foundation, Inc. nor the
#    names of its contributors may be used to endorse or promote products
#    derived from this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS
# FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
# COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
# INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
# BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
# LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN
# ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

"""
Resolves release command context, directory-based defaults, and SSH URL transformations.
"""

import os
import re
from urllib.parse import urlparse

from bloom.git import get_remote_url
from bloom.rosdistro_api import get_distribution_file

_SCP_URL_RE = re.compile(r'^[^/@\s]+@([^/:\s]+):(.+)$')


class ReleaseContextError(Exception):
    """Raised when release context or URL settings cannot be resolved."""


class ReleaseContext:
    """Resolved release configuration gathered before running release steps."""

    def __init__(
        self,
        repository,
        track,
        ros_distro,
        override_release_repository_url=None,
        override_release_repository_push_url=None,
        push_ssh=False,
        origin_url=None,
    ):
        self.repository = repository
        self.track = track
        self.ros_distro = ros_distro
        self.override_release_repository_url = override_release_repository_url
        self.override_release_repository_push_url = override_release_repository_push_url
        self.push_ssh = push_ssh
        self.origin_url = origin_url


def _strip_git_suffix(path):
    if path.endswith('.git'):
        return path[:-4]
    return path


def normalize_git_url(url):
    """
    Normalize a git remote URL into a canonical tuple for comparison.

    :returns: ``('network', host, path)``, ``('local', '', path)``, or ``None``
    """
    if not url:
        return None
    url = url.strip()
    if not url:
        return None

    if '://' not in url:
        scp_match = _SCP_URL_RE.match(url)
        if scp_match:
            host = scp_match.group(1).lower()
            path = _strip_git_suffix(scp_match.group(2).strip('/'))
            if not path:
                return None
            return ('network', host, path)
        if os.path.isabs(url):
            return ('local', '', _strip_git_suffix(os.path.normpath(url)))
        return None

    parsed = urlparse(url)
    if parsed.scheme == 'file':
        if not parsed.path:
            return None
        return ('local', '', _strip_git_suffix(os.path.normpath(parsed.path)))

    if parsed.scheme in ('http', 'https', 'ssh', 'git'):
        host = (parsed.hostname or '').lower()
        path = _strip_git_suffix(parsed.path.strip('/'))
        if not host or not path:
            return None
        return ('network', host, path)

    return None


def git_url_to_ssh(url):
    """
    Convert an HTTP(S)/git repository URL to SCP-style SSH format.

    Already-SSH URLs (``git@...`` or ``ssh://...``) are returned unchanged.
    """
    if not url or not url.strip():
        raise ReleaseContextError("No release repository URL available to convert to SSH.")
    url = url.strip()

    if url.startswith('ssh://'):
        return url
    if '://' not in url and _SCP_URL_RE.match(url):
        return url

    parsed = urlparse(url)
    if parsed.scheme in ('http', 'https', 'git'):
        if parsed.port is not None:
            raise ReleaseContextError(
                "Cannot convert release repository URL '{0}' with an explicit port to SSH.".format(url)
            )
        host = parsed.hostname
        path = parsed.path.strip('/')
        if not host or not path:
            raise ReleaseContextError(
                "Cannot convert release repository URL '{0}' to an SSH URL.".format(url)
            )
        if not path.endswith('.git'):
            path += '.git'
        return 'git@{0}:{1}'.format(host, path)

    raise ReleaseContextError(
        "Cannot convert release repository URL '{0}' to an SSH URL.".format(url)
    )


def _iter_repo_urls(repo_data):
    for attr in ('release_repository', 'source_repository', 'doc_repository'):
        repo_entry = getattr(repo_data, attr, None)
        if repo_entry is not None and getattr(repo_entry, 'url', None):
            yield repo_entry.url


def infer_repository_from_origin(origin_url, distribution_file, distro):
    """
    Match a git origin URL against repositories in the target distribution file.

    Only inspects ``distribution_file`` (no fallback to other distributions or
    interactive prompts). Raises ``ReleaseContextError`` if zero or multiple
    repositories match.
    """
    origin_norm = normalize_git_url(origin_url)
    if origin_norm is None:
        raise ReleaseContextError(
            "Could not parse git origin URL '{0}'.".format(origin_url)
        )

    origin_ci = (origin_norm[0], origin_norm[1], origin_norm[2].lower())
    exact_matches = []
    ci_matches = []

    for repo_name, repo_data in distribution_file.repositories.items():
        matched_exact = False
        matched_ci = False
        for candidate_url in _iter_repo_urls(repo_data):
            candidate_norm = normalize_git_url(candidate_url)
            if candidate_norm is None:
                continue
            if candidate_norm == origin_norm:
                matched_exact = True
                break
            candidate_ci = (candidate_norm[0], candidate_norm[1], candidate_norm[2].lower())
            if candidate_ci == origin_ci:
                matched_ci = True
        if matched_exact:
            exact_matches.append(repo_name)
        elif matched_ci:
            ci_matches.append(repo_name)

    matches = exact_matches or ci_matches
    if not matches:
        raise ReleaseContextError(
            "Could not find a repository matching git origin '{0}' in the '{1}' distribution file. "
            "Pass the repository name explicitly.".format(origin_url, distro)
        )
    if len(matches) > 1:
        raise ReleaseContextError(
            "Git origin '{0}' matches multiple repositories in the '{1}' distribution file: {2}. "
            "Pass the repository name explicitly.".format(origin_url, distro, ', '.join(sorted(matches)))
        )
    return matches[0]


def resolve_repository(explicit_repository, distro, directory=None, get_distribution_file_fn=None):
    """
    Resolve the rosdistro repository name from CLI input or local git origin.

    Returns ``(repository, origin_url)`` where ``origin_url`` is populated only
    when inferred from git.
    """
    if explicit_repository is not None:
        return explicit_repository, None

    origin_url = get_remote_url('origin', directory=directory)
    if origin_url is None:
        raise ReleaseContextError(
            "No repository specified and current directory is not in a git repository with an 'origin' remote."
        )

    distro_file_fn = get_distribution_file_fn or get_distribution_file
    distribution_file = distro_file_fn(distro)
    repository = infer_repository_from_origin(origin_url, distribution_file, distro)
    return repository, origin_url


def resolve_release_context(args, directory=None, get_distribution_file_fn=None):
    """
    Resolve CLI and working-directory defaults into a ReleaseContext.
    """
    override_push_url = getattr(args, 'override_release_repository_push_url', None)
    push_ssh = getattr(args, 'push_ssh', False)
    if override_push_url is not None and push_ssh:
        raise ReleaseContextError(
            "Cannot specify both --override-release-repository-push-url and --push-ssh."
        )

    track = args.track if args.track is not None else args.ros_distro
    repository, origin_url = resolve_repository(
        args.repository,
        args.ros_distro,
        directory=directory,
        get_distribution_file_fn=get_distribution_file_fn,
    )
    return ReleaseContext(
        repository=repository,
        track=track,
        ros_distro=args.ros_distro,
        override_release_repository_url=getattr(args, 'override_release_repository_url', None),
        override_release_repository_push_url=override_push_url,
        push_ssh=push_ssh,
        origin_url=origin_url,
    )
