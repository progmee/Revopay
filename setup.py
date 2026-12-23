from setuptools import setup, find_packages

setup(
    name="pyrevolut",
    packages=find_packages(),
    version='0.1',
    description='A lightweight Python library to interact with the Revolut Merchant API.',
    author='Progme',
    python_requires='>=3.9',
    install_requires=[
        'requests>=2.27',  # requests.JSONDecodeError was added in 2.27
        'iso4217',
    ]
)
