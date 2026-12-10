from ..utils.common import in_temporary_directory
from ..utils.common import user


def test_bloom_release_dash_h():
    assert 0 == user('bloom-release -h'), "Exited with non-zero status."


@in_temporary_directory
def test_bloom_release_push_ssh_mutually_exclusive(directory=None):
    ret = user(
        'bloom-release foo --rosdistro melodic --push-ssh '
        '--override-release-repository-push-url git@github.com:org/foo-release.git',
        directory=directory,
        auto_assert=False,
    )
    assert ret != 0, "Expected non-zero exit when --push-ssh and --override-release-repository-push-url are combined."
