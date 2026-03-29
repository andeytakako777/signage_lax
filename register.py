#!/usr/bin/env python3
import hashlib

def generate_register_code(machine_id):
    machine_id = machine_id.strip().upper()
    raw = f"LAX-DS-{machine_id}-V12"
    h = hashlib.sha256(raw.encode()).hexdigest().upper()
    return f"LAX-{h[:4]}-{h[4:8]}-{h[8:12]}-{h[12:16]}"

def main():
    print("=" * 50)
    print("  LAX REGISTER CODE GENERATOR")
    print("=" * 50)

    while True:
        print()
        machine_id = input("Masukkan Machine ID (ENTER untuk keluar): ").strip()

        if not machine_id:
            print("\nKeluar.")
            break

        reg_code = generate_register_code(machine_id)

        print("\n[✓] Register Code:")
        print(f"    {reg_code}")

if __name__ == "__main__":
    main()