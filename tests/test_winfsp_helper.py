from telegramdrive import winfsp_fs


def test_remote_of_windows_path():
    assert winfsp_fs._remote_of("\\docs\\a.txt") == "/docs/a.txt"
    assert winfsp_fs._remote_of("\\") == "/"


def test_to_filetime():
    # 1970-01-01 UTC in Windows FILETIME
    assert winfsp_fs._to_filetime(0) == 116444736000000000
