# Creating user-service from its implementation_plan file [cursor]
Generate a Python program that follows the requirements in services/user-service/implementation_plan.md. For each function, provide a comment that shows how it works and why it was implemented.

# Creating order, payment, and product services from their implementation_plan files [cursor]
For each of the following files, repeat the previous steps of creating a Python program from the requirements in an implementation_plan.md file with comments:
-services/order-service/implementation_plan.md
-services/payment-service/implementation_plan.md
-services/product-service/implementation_plan.md
Do not create results for all programs in the services/user-service folder. Create the resulting programs in the folders of the corresponding implementation_plan files (results for the order-service implementation_plan file affects only order-service folder, results for the payment-service implementation_plan file affects only payment-service folder, etc)

# Creating programs that test each calls in the services (success and failure) [cursor]
For each of the following files, create a Python program that runs each GET/POST command present in the file:
-services/order-service/main.py
-services/payment-service/main.py
-services/product-service/main.py
-services/user-service/main.py
Include requests that successfully calls each request and requests that purposely fail each request. Save each created program in each corresponding service folder with the program name "TestCalls.py".

# Creating api-gateway from its implementation_plan file as well as a program that tests each call (success and failure) [GitHub copilot]
Generate a Python program that follows the requirements in services/api-gateway/implementation_plan.md. For each function, provide a comment that shows how it works and why it was implemented. Also create a program that tests each GET/POST command present in the resulting main.py file. Save this program in services/api-gateway with the name "TestCalls.py".

# Revising the generated files from api-gateway to work with implementation_plan and other services [gemini]
Review each Python programs in the scripts/api-gateway/app directory and revise them to work with the specifications from the scripts/api-gateway/implementation_plan.md file.
The Python programs must follow the specifications in the implementation_plan.md file along with the other services in the scripts/services folder (not including ai-agent).

# Reattempt creating api-gateway from its implementation_plan file as well as a program that tests each call (success and failure) [gemini]
Generate a Python program that follows the requirements in services/api-gateway/implementation_plan.md. For each function, provide a comment that shows how it works and why it was implemented. The generated program must be able to complete the requirements listed under the Definition of done section in the implementation_plan.md file.
In addition, curl calls made with the localhost:8080 port that calls endpoints shared by other services should have the same functionality as running the endpoint from the other service (example: curl localhost:8080/users/1 must have the same functionality as running curl localhost:8001/users/1).
Also create a program that tests each GET/POST command present in the resulting main.py file. Save this program in services/api-gateway with the name "TestCalls.py".