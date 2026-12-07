from pathlib import Path
from PySide6.QtWidgets import QApplication, QLabel
from PySide6.QtUiTools import QUiLoader
from PySide6.QtGui import QPixmap
import sys

from PySide6 import QtWidgets
from PySide6 import QtGui, QtCore
from PySide6.QtCore import * 
from PySide6.QtGui import *
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox
from vision import hand_tracker

import cv2
import numpy as np # cv2 mat is wrapped by numpy

class GameUI(QObject):

    def __init__(self, rounds, rule, vision):
        super().__init__()
        self.vision = vision
        self.ui_dir = Path(__file__).resolve().parent
        loader = QUiLoader()
        self.gameOngoing = loader.load(str(self.ui_dir / "scoreboard_ui.ui"))
        self.timer = QTimer()
        self.rounds_to_win = rounds
        self.gameRule = rule 
        
        self.timer.timeout.connect(self.display_video_stream)
        self.timer.start(30)

        self.rule = ['BO10 Regular\nR.P.S.', 'BO3 Regular\nR.P.S.'] 
        # ^^ just a place holder, we can put in any other rules we come up with --Faye

    @Slot(str)
    def set_game_text(self, text):
        self.gameOngoing.gameText.setText(text)

    def show(self):
        self.gameOngoing.show()

    def setPlayerScore(self, score):
        self.gameOngoing.playerScore.setText(str(score))

    def setCompScore(self, score):
            self.gameOngoing.computerScore.setText(str(score))

    @Slot(int, int)
    def set_scores(self, player_score, arm_score):
        self.setPlayerScore(player_score)
        self.setCompScore(arm_score)

    def setGameRule(self, mode):
         self.gameOngoing.comgameRuleputerScore.setText(self.rule[mode])

    def display_video_stream(self):
        latest_frame = getattr(self.vision, "latest_frame", None)
        if latest_frame is None:
            return

        frame = latest_frame()
        #if frame is not None:
        #    self.display(cv2.resize(frame, (300, 200)))
        if frame is not None:
            height, width = frame.shape[:2]
            print(f"Tracker output: {width} × {height}")

    def display(self, frame):
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        #frame = cv2.flip(frame, 1)
        image = QImage(
            frame, frame.shape[1], frame.shape[0],
            frame.strides[0], QImage.Format_RGB888,
        )
        self.gameOngoing.cameraFeed.setPixmap(QPixmap.fromImage(image))

class StartScreen(QObject):
    settings_confirmed = Signal(int)

    def __init__(self, vision):
        super().__init__()
        self.vision = vision
        self.ui_dir = Path(__file__).resolve().parent
        loader = QUiLoader()
        self.startScreen = loader.load(str(self.ui_dir / "start.ui"))
        self.rounds_to_win = None
        self.gameRule = None
        self.startScreen.confirmRules.clicked.connect(self.submit) 

        self.rule = ['BO10 Regular\nR.P.S.', 'BO3 Regular\nR.P.S.'] 
        # ^^ just a place holder, we can put in any other rules we come up with --Faye

    def show(self):
        self.startScreen.show()

    def gameUIStart(self):
        gui.show()

    def getRounds(self):
        return self.battleNum

    def getRule(self):
        return self.gameRule

    def submit(self):
        try:
            rounds_to_win = int(self.startScreen.boWhat.toPlainText().strip())
            if rounds_to_win < 1:
                raise ValueError
        except ValueError:
            QMessageBox.warning(
                self.startScreen, "Invalid rounds", "Enter a positive whole number."
            )
            return

        self.rounds_to_win = rounds_to_win
        self.gameRule = self.startScreen.comboBox.currentText()
        self.game_ui = GameUI(self.rounds_to_win, self.gameRule, self.vision)
        self.settings_confirmed.emit(rounds_to_win)
        self.game_ui.show()
        self.startScreen.close()
    

if __name__ == "__main__":
    app = QApplication([])

    gui = StartScreen()
    gui.show()

    app.exec()