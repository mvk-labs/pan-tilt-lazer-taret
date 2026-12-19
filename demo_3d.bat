@echo off
title Pan-Tilt Lazer Taret - Canli 3D Demo (Donanimsiz)
cd /d "%~dp0"
python "software\main.py" --demo-3d
if errorlevel 1 pause
