#!/usr/bin/env python3
"""
Tool Demonstration: Regular LLM vs Tool-Augmented Response

This script demonstrates the difference between asking an LLM a question directly
vs. using a tool to get accurate, real-time information.
"""

import datetime
from typing import Dict, Any
import json

# Mock LLM responses (simulating what GPT might say without tools)
def mock_llm_response(prompt: str) -> str:
    """Simulate what a regular LLM might respond with"""
    if "what day is it" in prompt.lower():
        return "I don't have real-time access to the current date. Based on my last training data, I can tell you general information about dates, but for the current date, you'd need to check a reliable source or use a tool that can access the current time."
    elif "current date" in prompt.lower():
        return "As an AI language model, I don't have real-time access to the current date. My knowledge is based on training data up to my last update. To get the current date, you would need to use a system tool or check your device's date settings."
    else:
        return "I'm not sure how to help with that specific request."

# Tool function to get current date/time
def get_current_datetime() -> Dict[str, Any]:
    """
    Tool function that returns the current date and time.
    This simulates what a real tool would do.
    """
    now = datetime.datetime.now()

    return {
        "current_date": now.strftime("%Y-%m-%d"),
        "current_time": now.strftime("%H:%M:%S"),
        "day_of_week": now.strftime("%A"),
        "full_datetime": now.isoformat(),
        "timestamp": now.timestamp()
    }

def demonstrate_regular_llm():
    """Demonstrate what happens when we ask an LLM without tools"""
    print("=" * 60)
    print("DEMONSTRATION 1: Regular LLM Response (No Tools)")
    print("=" * 60)

    prompt = "What day is it today?"
    print(f"User: {prompt}")

    response = mock_llm_response(prompt)
    print(f"LLM: {response}")
    print("\n❌ Problem: The LLM can't give accurate, real-time information!")
    print("   It only knows information up to its last training cut-off.\n")

def demonstrate_tool_augmented():
    """Demonstrate what happens when we use tools"""
    print("=" * 60)
    print("DEMONSTRATION 2: Tool-Augmented Response")
    print("=" * 60)

    prompt = "What day is it today?"
    print(f"User: {prompt}")

    # Step 1: LLM decides to use a tool
    print("LLM: I need to use a tool to get the current date accurately.")

    # Step 2: Tool execution
    print("🔧 Executing tool: get_current_datetime()")
    tool_result = get_current_datetime()

    # Step 3: LLM uses tool result to respond
    day = tool_result["day_of_week"]
    date = tool_result["current_date"]
    time = tool_result["current_time"]

    print(f"LLM: Based on the tool results, today is {day}, {date}.")
    print(f"      The current time is {time}.")
    print("\n✅ Success: Using tools gives accurate, real-time information!\n")

def show_tool_details():
    """Show what the tool actually returns"""
    print("=" * 60)
    print("TOOL DETAILS: What get_current_datetime() Returns")
    print("=" * 60)

    result = get_current_datetime()
    print("Tool Result:")
    print(json.dumps(result, indent=2))

    print(f"\nThe tool provides:")
    print(f"• Current date: {result['current_date']}")
    print(f"• Day of week: {result['day_of_week']}")
    print(f"• Current time: {result['current_time']}")
    print(f"• Full datetime: {result['full_datetime']}")
    print(f"• Unix timestamp: {result['timestamp']}")

def main():
    """Run the complete demonstration"""
    print("🚀 TOOL DEMONSTRATION: LLM vs Tool-Augmented LLM")
    print("This shows why tools are powerful for getting real-time information\n")

    # Show regular LLM limitation
    demonstrate_regular_llm()

    # Show tool-augmented approach
    demonstrate_tool_augmented()

    # Show what tools can provide
    show_tool_details()

    print("=" * 60)
    print("KEY TAKEAWAY:")
    print("• Regular LLMs have knowledge cut-offs and can't access real-time data")
    print("• Tool-augmented LLMs can use tools to get current information")
    print("• Tools bridge the gap between training data and real-world needs")
    print("=" * 60)

if __name__ == "__main__":
    main()
