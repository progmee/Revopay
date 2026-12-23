from pathlib import Path
from setuptools import setup, find_packages

long_description = Path(__file__).with_name('README.md').read_text(encoding='utf-8')

setup(
    name="Revopay",  # Distribution name; the import package stays lowercase per PEP 8
    packages=find_packages(),
    version='0.1',
    description='Unofficial Python client for the Revolut Merchant API: orders and webhooks.',
    long_description=long_description,
    long_description_content_type='text/markdown',
    author='Progme',
    url='https://github.com/progmee/Revopay',
    license='MIT',
    keywords=['revolut', 'merchant', 'payments', 'orders', 'webhooks', 'api'],
    python_requires='>=3.9',
    install_requires=[
        'requests>=2.27',  # requests.JSONDecodeError was added in 2.27
        'iso4217',
    ],
    extras_require={
        'dev': ['pytest'],
    }
)
