if __name__ == "__main__":
    try:
        validate_config()
        check_once()

    except KeyboardInterrupt:
        print("Programm beendet.")

    except Exception as error:
        print(f"Programmfehler: {error}")
        raise
