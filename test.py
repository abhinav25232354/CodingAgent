# Exception Handling for Factorial Calculation

def factorial(n):
    try:
        if not isinstance(n, int):
            raise TypeError("Input must be an integer.")
        if n < 0:
            raise ValueError("Input must be a non-negative integer.")
        return factorial_helper(n)
    except TypeError as e:
        print(f"TypeError: {e}")
    except ValueError as e:
        print(f"ValueError: {e}")

def factorial_helper(n):
    if n == 0 or n == 1:
        return 1
    else:
        return n * factorial_helper(n-1)

try:
    num = int(input("Enter a number: "))
    result = factorial(num)
    print(f"The factorial of {num} is {result}.")
except Exception as e:
    print(f"An error occurred: {e}")