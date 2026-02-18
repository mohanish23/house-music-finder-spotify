from setuptools import setup, find_packages

setup(
    name="housefinder",
    version="0.1.0",
    packages=find_packages(),
    install_requires=[
        "spotipy>=2.24.0",
        "click>=8.1.0",
        "python-dotenv>=1.0.0",
        "tabulate>=0.9.0",
    ],
    entry_points={
        "console_scripts": [
            "housefinder=housefinder.cli:cli",
        ],
    },
)
