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

import cv2
import numpy as np # cv2 mat is wrapped by numpy

class GameUI:

    def __init__(self):
        self.ui_dir = Path(__file__).resolve().parent
        loader = QUiLoader()
        self.gameOngoing = loader.load(str(self.ui_dir / "scoreboard_ui.ui"))
        self.timer = QTimer()
        self.battleNum = None
        self.gameRule = None
        self.startScreen.confirmRules.clicked.connect(self.submit) 
        
        self.timer.timeout.connect(self.display_video_stream)
        self.cap = cv2.VideoCapture(1) # Open default camera
        self.timer.start(30)

        self.rule = ['BO10 Regular\nR.P.S.', 'BO3 Regular\nR.P.S.'] 
        # ^^ just a place holder, we can put in any other rules we come up with --Faye


    def show(self):
        self.gameOngoing.show()

    ''' MAIN GAME SCREEN '''
    def setPlayerScore(self, score):
        self.gameOngoing.playerScore.setText(str(score))

    def setCompScore(self, score):
            self.gameOngoing.computerScore.setText(str(score))

    def setGameRule(self, mode):
         self.gameOngoing.comgameRuleputerScore.setText(self.rule[mode])

    def setGameRule(self, text):
            self.gameOngoing.gameText.setText(text)

    def display_video_stream(self):
        ret, frame = self.cap.read() # Get status and frame
        if ret:
            self.display(frame) 

    def display(self, frame):
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        frame = cv2.flip(frame, 1)
        image = QImage(frame, frame.shape[1], frame.shape[0], 
                        frame.strides[0], QImage.Format_RGB888)
        
        self.gameOngoing.cameraFeed.setPixmap(QPixmap.fromImage(image))

class StartScreen(QObject):
    settings_confirmed = Signal(int)

    def __init__(self):
        super().__init__()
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

    ''' START SCREEN '''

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
        self.rounds_to_win = self.startScreen.comboBox.currentText()
        self.settings_confirmed.emit(rounds_to_win)
        #self.startScreen.close()
    

if __name__ == "__main__":
    app = QApplication([])

    gui = ScoreboardUI()
    gui.show()

    app.exec()