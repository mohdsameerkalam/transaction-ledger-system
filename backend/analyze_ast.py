import sys
import ast

# Read the file as text
with open('app/db/models.py', 'r') as f:
    code = f.read()

# Parse it as an AST
tree = ast.parse(code)

# Find the IdempotencyKey class
for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == 'IdempotencyKey':
        print("IdempotencyKey class found")
        print("Class body statements:")
        for item in node.body:
            if isinstance(item, ast.Assign):
                for target in item.targets:
                    if isinstance(target, ast.Name):
                        print(f"  {target.id} = ...")
            elif isinstance(item, ast.Expr):
                if isinstance(item.value, ast.Constant):
                    print(f"  (docstring)")
