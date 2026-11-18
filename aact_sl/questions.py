import yaml
def load_questions(path: str) -> list[dict]:
    with open(path, encoding='utf-8') as f:
        questions = yaml.safe_load(f)
    return questions
