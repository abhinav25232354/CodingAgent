def factorial(n):
    """Calculate factorial of a number using recursion."""
    if n < 0:
        raise ValueError("Factorial is not defined for negative numbers")
    elif n == 0 or n == 1:
        return 1
    else:
        return n * factorial(n - 1)


if __name__ == "__main__":
    try:
        num = int(input("Enter a non-negative integer to calculate its factorial: "))
        result = factorial(num)
        print(f"{num}! = {result}")
    except ValueError as e:
        print(e)