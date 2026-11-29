"""A command-line calculator built to practise logic and loops.

Run:  python calculator.py

Where the practice happens:
  - while loop ........ the main menu keeps running until you quit
  - while + try/except . input validation that re-asks until the value is valid
  - for loop .......... factorial, power, Fibonacci, primes, history, averages
  - if / elif / else .. choosing the operation, guarding against bad input
  - boolean logic ..... prime check, even/odd, divisibility
"""

history = []  # every result is stored here as text


# ---------- Input helpers (while loops) ----------
def ask_number(prompt):
    """Keep asking until the user types a valid number."""
    while True:
        text = input(prompt).strip()
        try:
            value = float(text)
        except ValueError:
            print("  Please enter a number.")
            continue
        return int(value) if value.is_integer() else value


def ask_whole_number(prompt, minimum=0):
    """Keep asking until the user types a whole number >= minimum."""
    while True:
        value = ask_number(prompt)
        if isinstance(value, int) and value >= minimum:
            return value
        print(f"  Please enter a whole number that is {minimum} or more.")


def ask_numbers(prompt):
    """Collect numbers until the user types 'done'."""
    numbers = []
    print(prompt + " (type 'done' to finish)")
    while True:
        text = input(f"  number {len(numbers) + 1}: ").strip().lower()
        if text == "done":
            if numbers:
                return numbers
            print("  Enter at least one number first.")
            continue
        try:
            numbers.append(float(text))
        except ValueError:
            print("  Not a number. Try again, or type 'done'.")


# ---------- Basic maths (if / elif / else) ----------
def basic(op):
    a = ask_number("First number: ")
    b = ask_number("Second number: ")
    if op == "+":
        return a + b
    elif op == "-":
        return a - b
    elif op == "*":
        return a * b
    elif op == "/":
        if b == 0:
            return "Error: cannot divide by zero"
        return a / b
    elif op == "%":
        if b == 0:
            return "Error: cannot take a remainder with zero"
        return a % b


# ---------- Loop-powered features (for loops) ----------
def factorial():
    n = ask_whole_number("Number: ")
    result = 1
    for i in range(2, n + 1):
        result *= i
    return f"{n}! = {result}"


def power():
    base = ask_number("Base: ")
    exp = ask_whole_number("Exponent (whole number): ")
    result = 1
    for _ in range(exp):  # multiply `base` into result `exp` times
        result *= base
    return f"{base}^{exp} = {result}"


def fibonacci():
    count = ask_whole_number("How many terms? ", minimum=1)
    a, b = 0, 1
    terms = []
    for _ in range(count):
        terms.append(a)
        a, b = b, a + b
    return "Fibonacci: " + ", ".join(map(str, terms))


def is_prime(n):
    if n < 2:
        return False
    for d in range(2, int(n ** 0.5) + 1):  # only check up to sqrt(n)
        if n % d == 0:
            return False  # found a divisor, so not prime
    return True


def primes():
    limit = ask_whole_number("List primes up to: ", minimum=2)
    found = [n for n in range(2, limit + 1) if is_prime(n)]
    return f"{len(found)} primes up to {limit}: " + ", ".join(map(str, found))


def check_number():
    n = ask_whole_number("Whole number to check: ")
    parity = "even" if n % 2 == 0 else "odd"
    prime = "prime" if is_prime(n) else "not prime"
    divisors = [d for d in range(1, n + 1) if n % d == 0] if 0 < n <= 10_000 else []
    extra = f", divisors: {divisors}" if divisors else ""
    return f"{n} is {parity} and {prime}{extra}"


def stats():
    numbers = ask_numbers("Enter your numbers")
    total = 0
    biggest = smallest = numbers[0]
    for x in numbers:
        total += x
        if x > biggest:
            biggest = x
        if x < smallest:
            smallest = x
    mean = total / len(numbers)
    return (f"count={len(numbers)} sum={total:g} average={mean:g} "
            f"min={smallest:g} max={biggest:g}")


def show_history():
    if not history:
        return "No calculations yet."
    lines = []
    for i, item in enumerate(history, start=1):
        lines.append(f"  {i}. {item}")
    return "History:\n" + "\n".join(lines)


# ---------- Main menu (while loop + dispatch) ----------
MENU = """
===== Calculator =====
 +  add          -  subtract
 *  multiply     /  divide      %  remainder
 f  factorial    p  power       n  Fibonacci
 r  primes       c  check a number
 s  statistics   h  history     q  quit
"""

ACTIONS = {
    "f": factorial, "p": power, "n": fibonacci,
    "r": primes, "c": check_number, "s": stats,
}


def main():
    while True:  # runs until the user chooses 'q'
        print(MENU)
        choice = input("Choose: ").strip().lower()

        if choice == "q":
            print("Goodbye!")
            break
        elif choice == "h":
            print(show_history())
            continue
        elif choice in ("+", "-", "*", "/", "%"):
            result = basic(choice)
        elif choice in ACTIONS:
            result = ACTIONS[choice]()
        else:
            print("Unknown choice. Pick one from the menu.")
            continue

        print("Result:", result)
        history.append(str(result))


if __name__ == "__main__":
    main()
