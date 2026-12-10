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
Resolves release command context and SSH URL transformations.
"""

import re
from urllib.parse import urlparse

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
    ):
        self.repository = repository
        self.track = track
        self.ros_distro = ros_distro
        self.override_release_repository_url = override_release_repository_url
        self.override_release_repository_push_url = override_release_repository_push_url
        self.push_ssh = push_ssh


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


def resolve_release_context(args):
    """
    Resolve CLI release options into a ReleaseContext.
    """
    override_push_url = getattr(args, 'override_release_repository_push_url', None)
    push_ssh = getattr(args, 'push_ssh', False)
    if override_push_url is not None and push_ssh:
        raise ReleaseContextError(
            "Cannot specify both --override-release-repository-push-url and --push-ssh."
        )

    track = args.track if args.track is not None else args.ros_distro
    return ReleaseContext(
        repository=args.repository,
        track=track,
        ros_distro=args.ros_distro,
        override_release_repository_url=getattr(args, 'override_release_repository_url', None),
        override_release_repository_push_url=override_push_url,
        push_ssh=push_ssh,
    )
