
from sqlalchemy import text

from backend.core.logging_config import (
    configure_logging,
    shutdown_logging,
)

from backend.database.transaction import (
    TransactionManager,
)


def main():

    configure_logging()

    transaction_manager = TransactionManager()

    try:

        print("\n1. Verifying successful transaction")

        with transaction_manager.transaction() as session:

            database_name = session.execute(
                text("SELECT current_database()")
            ).scalar_one()

            result = session.execute(
                text("SELECT 10 + 20")
            ).scalar_one()

            print("Connected database:", database_name)

            print("Query result:", result)

            assert result == 30

        print("Transaction completed successfully.")

        print("\n2. Verifying exception propagation")

        try:

            with transaction_manager.transaction() as session:

                session.execute(
                    text("SELECT 1")
                )

                raise RuntimeError(
                    "Simulated business operation failure"
                )

        except RuntimeError as exc:

            print("Expected exception received:", exc)

        else:

            raise AssertionError(
                "Expected exception was not raised."
            )

        print("\n3. Verifying database connection reuse")

        with transaction_manager.transaction() as session:

            result = session.execute(
                text("SELECT 100")
            ).scalar_one()

            assert result == 100

            print("Query result:", result)

        print(
            "\nTransaction manager verification successful."
        )

    finally:

        shutdown_logging()


if __name__ == "__main__":

    main()
