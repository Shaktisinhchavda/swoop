"""A small window to practise on. Writes everything that happens to it to the file in argv[1]."""
import sys

from PySide6.QtWidgets import (QApplication, QCheckBox, QLabel, QLineEdit, QListWidget, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

out = open(sys.argv[1], "a", encoding="utf-8", buffering=1)
app = QApplication(sys.argv)
w = QWidget()
w.setWindowTitle("Swoop practice")
box = QVBoxLayout(w)


def add(widget, name):
    widget.setAccessibleName(name)
    box.addWidget(widget)
    return widget


note = QLabel("Nothing yet")
box.addWidget(note)
for name in ("Apply", "Archive", "Send", "Reply", "Reply"):
    b = QPushButton(name)
    b.clicked.connect(lambda _=False, name=name: (note.setText(f"{name} was pressed"), out.write(f"press {name}\n")))
    box.addWidget(b)
check = QCheckBox("Dark mode")
check.toggled.connect(lambda on: out.write(f"dark {on}\n"))
box.addWidget(check)
search = add(QLineEdit("old words"), "Search")
search.returnPressed.connect(lambda: out.write(f"search {search.text()}\n"))
secret = add(QLineEdit(), "Password")
secret.setEchoMode(QLineEdit.EchoMode.Password)
secret.textChanged.connect(lambda t: out.write("SECRET TYPED\n"))
items = add(QListWidget(), "Files")
items.addItems(["invoice.pdf", "holiday.jpg"])
items.itemDoubleClicked.connect(lambda i: out.write(f"open {i.text()}\n"))
body = add(QPlainTextEdit(), "Body")
body.textChanged.connect(lambda: out.write(f"body {body.toPlainText()!r}\n"))
w.resize(420, 620)
w.move(120, 80)
w.show()
w.raise_()
out.write("ready\n")
app.exec()
