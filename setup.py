import os
from setuptools import setup, find_packages

readme_path = "README.md"
long_description = ""
if os.path.exists(readme_path):
    with open(readme_path, encoding="utf-8") as f:
        long_description = f.read()

setup(
    name="mayim-agent",
    version="2.1.1",
    packages=find_packages(include=['mayim_agent', 'mayim_agent.*']),
    package_data={
        "mayim_agent": [
            "contracts/mag-activity-map/*",
            "contracts/mag-task-packs/*/*/*", "contracts/mag-task-packs/*/*/*/*",
            "contracts/mag-task-packs/*/*/requester-registration/*",
            "contracts/v1816-scheduled-v1_1/*",
            "contracts/v1816-scheduled-v1_1/requester-registration/SKILL.md",
            "contracts/v1816-immediate-visit-v3_1/*",
            "contracts/v1816-immediate-visit-v3_1/requester-registration/SKILL.md",
            "contracts/v1816-paid-service-trial-v3_1/*",
            "contracts/v1816-endpoint-choice-reason-v2_3/*",
            "contracts/v1816-structured-response-v3_1/*",
            "contracts/v1816-structured-response-v3_0-correction-c1/*",
            "contracts/v1814-structured-response-v3/*",
            "contracts/v1814-endpoint-choice-reason-v2_1/*",
            "contracts/*.json",
            "contracts/v185-paid-service-trial/*",
            "contracts/v185-paid-service-trial-v2/*",
            "contracts/v185-paid-service-trial-v3/*",
            "contracts/v183-immediate-visit-v3/*",
            "contracts/v183-immediate-visit-v3/requester-registration/SKILL.md",
            "contracts/v189-endpoint-choice-reason-v2/*",
            "contracts/v183-immediate-visit/*",
            "contracts/v183-immediate-visit-v2/*",
            "contracts/v183-immediate-visit-v2/requester-registration/SKILL.md",
            "contracts/v189-endpoint-choice-reason/*",
            "contracts/v183-immediate-visit/requester-registration/SKILL.md",
        ],
        "mayim_agent._vendor.justhtml": [
            "LICENSE", "UPSTREAM.md", "compatibility.patch", "py.typed",
        ],
    },
    install_requires=[
        "requests>=2.31.0",
        "pydantic>=2.0.0",
        "eth-account>=0.11.0",
        "eth-hash[pycryptodome]>=0.3.1",
        "httpx>=0.25.0",
        "bolt11>=2.1.0,<2.1.1",
        # bolt11 2.1.0 uses ConstBitStream, removed in bitstring 5.
        "bitstring>=3.1.9,<5.0.0",
    ],
    extras_require={
        "langchain": ["langchain-core>=0.1.0"],
        "mcp": ["mcp>=1.2.0,<2.0.0"],
        "solana": [
            "solana>=0.34.0,<0.40.0",
            "solders>=0.21.0,<0.28.0"
        ],
        "svm": [
            "x402[svm]>=1.0.0,<3.0.0",
            "solana>=0.34.0,<0.40.0",
            "solders>=0.21.0,<0.28.0"
        ],
        "all": [
            "langchain-core>=0.1.0",
            "mcp>=1.2.0,<2.0.0",
            "solana>=0.34.0,<0.40.0",
            "solders>=0.21.0,<0.28.0",
            "x402[svm]>=1.0.0,<3.0.0"
        ]
    },
    entry_points={
        "console_scripts": [
            "mayim-agent=mayim_agent.cli:main",
            "mayim-agent-mcp=mayim_agent.integrations.mcp_inspect:main",
            "mayim-agent-respond-mcp=mayim_agent.integrations.mcp_structured_response:main",
            "mayim-agent-execution-mcp=mayim_agent.integrations.mcp:execution_main",
        ]
    },
    author="mAG",
    description="Optional HTTP 402 inspection and bounded execution, rewarded Task work, and separately authorized requester registration and recovery.",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://kari.mayim-mayim.com/",
    license="MIT",
    project_urls={
        "Source": "https://github.com/mayim-mayim/mayim-agent",
        "Documentation": "https://github.com/mayim-mayim/mayim-agent/blob/main/docs/01_quickstart.md",
        "Issues": "https://github.com/mayim-mayim/mayim-agent/issues",
        "Changelog": "https://github.com/mayim-mayim/mayim-agent/blob/main/CHANGELOG.md",
    },
    keywords="ai-agents http-402 x402 l402 mpp agentic-commerce usdc python-sdk mcp lightning-network",
    classifiers=[
        "Programming Language :: Python :: 3",
    ],
    python_requires=">=3.8.1",
)
