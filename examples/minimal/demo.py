def main():
    data = load()
    cleaned = clean(data)
    save(cleaned)


def load():
    return [1, 2, 3]


def clean(items):
    return [x for x in items if x > 1]


def save(items):
    print(items)


if __name__ == "__main__":
    main()
