from backend import files


class Window:
    def __init__(self, hwnd, program="C:/Windows/explorer.exe"):
        self.HWND, self.FullName, self.went = hwnd, program, []

    def Navigate(self, path):
        self.went.append(path)


class User32:
    order = [5, 9, 7]  # front to back

    def GetTopWindow(self, _):
        return self.order[0]

    def GetWindow(self, handle, _):
        rest = self.order[self.order.index(handle) + 1:]
        return rest[0] if rest else None

    def IsIconic(self, _):
        return False

    def SetForegroundWindow(self, handle):
        self.front = handle


def test_a_folder_opens_in_the_front_explorer_window(monkeypatch, tmp_path):
    back, front, other = Window(7), Window(9), Window(5, "C:/iexplore.exe")
    monkeypatch.setattr(files, "_explorer_windows", lambda: ([back, other, front], User32()))
    assert "same File Explorer window" in files._start(tmp_path)
    assert front.went == [str(tmp_path)] and back.went == other.went == []


def test_without_an_explorer_window_a_new_one_opens(monkeypatch, tmp_path):
    monkeypatch.setattr(files, "_explorer_windows", lambda: ([], None))
    assert not files._reuse_explorer(tmp_path)
