from dotenv import load_dotenv
from openai import OpenAI

from aid.llm.extractor import extract_directions

load_dotenv()
client = OpenAI()

sentences = [
    "노출 업, 클릭 다운",
    "전주 CTR 10% 이번 주 CTR 13%",
    "이번 주 CPC 980원이고 지난주는 1020원이었어",
    "CTR 10%",
    "전환은 그대로야",
    "클릭이 오르면 어떻게 돼?",
]

for sentence in sentences:
    print(sentence)
    print(extract_directions(client, [{"role": "user", "content": sentence}]))